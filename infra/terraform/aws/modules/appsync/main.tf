terraform {
  required_providers {
    time = {
      source  = "hashicorp/time"
      version = "~> 0.12"
    }
  }
}

# Extend the listener key's Expires in-place every 180 days. `time_rotating.unix`
# is the next rotation timestamp (now + 180d), so adding 15552000s (180d) keeps
# Expires at ~360d from now, safely under the 365-day AWS AppSync ApiKey limit.
resource "time_rotating" "listener_key" {
  rotation_days = 180
}

# AppSync Events API provisioned via CloudFormation so hashicorp/aws ~> 5.0 supports
# AWS::AppSync::Api and AWS::AppSync::ChannelNamespace without a v6 provider upgrade.
resource "aws_cloudformation_stack" "events" {
  name = "${var.project_name}-${var.environment}-appsync-events"

  template_body = jsonencode({
    AWSTemplateFormatVersion = "2010-09-09"
    Description              = "AppSync Events WebSocket API for 1,000-listener subtitle fan-out"
    Resources = {
      AppSyncEventApi = {
        Type = "AWS::AppSync::Api"
        Properties = {
          Name = "${var.project_name}-${var.environment}-events"
          EventConfig = {
            AuthProviders = [
              { AuthType = "API_KEY" },
              { AuthType = "AWS_IAM" },
            ]
            ConnectionAuthModes       = [{ AuthType = "API_KEY" }]
            DefaultPublishAuthModes   = [{ AuthType = "AWS_IAM" }]
            DefaultSubscribeAuthModes = [{ AuthType = "API_KEY" }]
          }
          Tags = [
            { Key = "Name", Value = "${var.project_name}-${var.environment}-appsync" },
            { Key = "Environment", Value = var.environment },
          ]
        }
      }
      RoomsNamespace = {
        Type = "AWS::AppSync::ChannelNamespace"
        Properties = {
          ApiId              = { "Fn::GetAtt" = ["AppSyncEventApi", "ApiId"] }
          Name               = "rooms"
          PublishAuthModes   = [{ AuthType = "AWS_IAM" }]
          SubscribeAuthModes = [{ AuthType = "API_KEY" }]
        }
      }
      ListenerApiKey = {
        Type = "AWS::AppSync::ApiKey"
        Properties = {
          ApiId       = { "Fn::GetAtt" = ["AppSyncEventApi", "ApiId"] }
          Description = "Subscribe-only listener key for AppSync Events"
          Expires     = time_rotating.listener_key.unix + 15552000
        }
      }
    }
    Outputs = {
      AppSyncApiId        = { Value = { "Fn::GetAtt" = ["AppSyncEventApi", "ApiId"] } }
      AppSyncApiArn       = { Value = { "Fn::GetAtt" = ["AppSyncEventApi", "ApiArn"] } }
      HttpEndpointDns     = { Value = { "Fn::GetAtt" = ["AppSyncEventApi", "Dns.Http"] } }
      RealtimeEndpointDns = { Value = { "Fn::GetAtt" = ["AppSyncEventApi", "Dns.Realtime"] } }
      ApiKey              = { Value = { "Fn::GetAtt" = ["ListenerApiKey", "ApiKey"] } }
    }
  })

  tags = {
    Name        = "${var.project_name}-${var.environment}-appsync"
    Environment = var.environment
  }
}
