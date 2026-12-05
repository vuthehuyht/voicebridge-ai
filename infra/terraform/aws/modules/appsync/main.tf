terraform {
  required_providers {
    time = {
      source  = "hashicorp/time"
      version = "~> 0.12"
    }
  }
}

# AppSync Realtime WebSocket API for 1,000-listener subtitle fan-out
resource "aws_appsync_graphql_api" "events" {
  name                = "${var.project_name}-${var.environment}-events"
  authentication_type = "API_KEY"

  additional_authentication_provider {
    authentication_type = "AWS_IAM"
  }

  schema = <<EOF
schema {
  query: Query
  mutation: Mutation
  subscription: Subscription
}

type Query {
  getRoomHealth(roomId: ID!): String
}

type SubtitleEvent @aws_api_key @aws_iam {
  roomId: ID!
  lang: String!
  seqId: Int!
  isFinal: Boolean!
  text: String!
  timestampMs: Float!
}

type Mutation @aws_iam {
  publishSubtitleEvent(
    roomId: ID!
    lang: String!
    seqId: Int!
    isFinal: Boolean!
    text: String!
    timestampMs: Float!
  ): SubtitleEvent @aws_iam
}

type Subscription {
  onSubtitleEvent(roomId: ID!, lang: String!): SubtitleEvent
    @aws_subscribe(mutations: ["publishSubtitleEvent"])
    @aws_api_key
    @aws_iam
}
EOF

  tags = {
    Name        = "${var.project_name}-${var.environment}-appsync"
    Environment = var.environment
  }
}

# Default API Key for Listeners Web Client
# Rotate the listener key every 180 days: the time_rotating trigger replaces the key (new value,
# created before the old one is destroyed) so it never silently expires after ~364 days.
resource "time_rotating" "listener_key" {
  rotation_days = 180
}

resource "aws_appsync_api_key" "listener_key" {
  api_id      = aws_appsync_graphql_api.events.id
  description = "Default public read key for listener subscription"
  expires     = timeadd(time_rotating.listener_key.rfc3339, "8736h") # 364 days (AWS limit < 365 days)

  lifecycle {
    create_before_destroy = true
    replace_triggered_by  = [time_rotating.listener_key]
  }
}

# None DataSource for pure Pub/Sub Event Fan-out (No compute/database cost)
resource "aws_appsync_datasource" "none" {
  api_id = aws_appsync_graphql_api.events.id
  name   = "NoneSource"
  type   = "NONE"
}

# Resolver for publishSubtitleEvent mutation
resource "aws_appsync_resolver" "publish" {
  api_id      = aws_appsync_graphql_api.events.id
  type        = "Mutation"
  field       = "publishSubtitleEvent"
  data_source = aws_appsync_datasource.none.name

  request_template = <<EOF
{
  "version": "2017-02-28",
  "payload": $util.toJson($context.arguments)
}
EOF

  response_template = <<EOF
$util.toJson($context.result)
EOF
}
