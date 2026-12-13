# Assume role policy for ECS tasks
data "aws_iam_policy_document" "ecs_tasks_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# 1. ECS Task Execution Role (Pull from ECR & write logs to CloudWatch)
resource "aws_iam_role" "ecs_execution_role" {
  name               = "${var.project_name}-${var.environment}-ecs-execution-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json

  tags = {
    Name        = "${var.project_name}-${var.environment}-ecs-execution-role"
    Environment = var.environment
  }
}

resource "aws_iam_role_policy_attachment" "ecs_execution" {
  role       = aws_iam_role.ecs_execution_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "ecs_execution_secrets" {
  count = length(var.secret_arns) > 0 ? 1 : 0
  name  = "${var.project_name}-${var.environment}-ecs-execution-secrets"
  role  = aws_iam_role.ecs_execution_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        {
          Sid    = "AllowReadRuntimeSecrets"
          Effect = "Allow"
          Action = [
            "secretsmanager:GetSecretValue"
          ]
          Resource = var.secret_arns
        }
      ],
      var.kms_key_arn != "" ? [
        {
          Sid    = "AllowDecryptSecretsKms"
          Effect = "Allow"
          Action = [
            "kms:Decrypt"
          ]
          Resource = [var.kms_key_arn]
        }
      ] : []
    )
  })
}

# 2. ECS Backend Task Role (Least-privilege AWS AI pipeline permissions)
resource "aws_iam_role" "ecs_backend_task_role" {
  name               = "${var.project_name}-${var.environment}-ecs-backend-task-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json

  tags = {
    Name        = "${var.project_name}-${var.environment}-ecs-backend-task-role"
    Environment = var.environment
  }
}

resource "aws_iam_policy" "backend_ai_and_data_policy" {
  name        = "${var.project_name}-${var.environment}-backend-ai-policy"
  description = "Permissions for FastAPI container to interact with Transcribe, Translate, Polly, Bedrock, DynamoDB, S3, and AppSync"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        # Amazon Transcribe Streaming (HTTP/2 & WebSocket)
        {
          Sid    = "AllowTranscribeStreaming"
          Effect = "Allow"
          Action = [
            "transcribe:StartStreamTranscription",
            "transcribe:StartStreamTranscriptionWebSocket"
          ]
          Resource = "*"
        },
        # Amazon Translate (Parallel N-Language MT)
        {
          Sid    = "AllowAmazonTranslate"
          Effect = "Allow"
          Action = [
            "translate:TranslateText"
          ]
          Resource = "*"
        },
        # Amazon Polly Neural (Demand-Driven TTS)
        {
          Sid    = "AllowAmazonPolly"
          Effect = "Allow"
          Action = [
            "polly:SynthesizeSpeech"
          ]
          Resource = "*"
        },
        # Amazon Bedrock (On-demand AI Meeting Summary via Foundation Model or Cross-Region Inference Profile)
        {
          Sid    = "AllowAmazonBedrock"
          Effect = "Allow"
          Action = [
            "bedrock:InvokeModel"
          ]
          Resource = [
            "arn:aws:bedrock:*::foundation-model/anthropic.claude-*haiku*",
            "arn:aws:bedrock:*::foundation-model/amazon.nova-lite*",
            "arn:aws:bedrock:*:*:inference-profile/global.anthropic.claude-*haiku*",
            "arn:aws:bedrock:*:*:inference-profile/apac.anthropic.claude-*haiku*",
            "arn:aws:bedrock:*:*:inference-profile/apac.amazon.nova-lite*",
            "arn:aws:bedrock:*:*:inference-profile/global.amazon.nova-2-lite*"
          ]
        },
        {
          Sid    = "AllowBedrockMarketplaceSubscription"
          Effect = "Allow"
          Action = [
            "aws-marketplace:ViewSubscriptions",
            "aws-marketplace:Subscribe"
          ]
          Resource = "*"
        },
        # S3: Media bucket read, write, and presigned URLs
        {
          Sid    = "AllowS3MediaOperations"
          Effect = "Allow"
          Action = [
            "s3:GetObject",
            "s3:PutObject",
            "s3:DeleteObject",
            "s3:ListBucket"
          ]
          Resource = [
            var.s3_bucket_arn,
            "${var.s3_bucket_arn}/*"
          ]
        },
        # AppSync: Publish subtitle events (IAM SigV4)
        {
          Sid    = "AllowAppSyncPublish"
          Effect = "Allow"
          Action = [
            "appsync:EventPublish"
          ]
          Resource = [
            "${var.appsync_api_arn}/*"
          ]
        },
        # Only the IAM-authenticated admin APIs need grants; public user-pool APIs
        # (SignUp, InitiateAuth, ChangePassword, ...) are authorized by client ID / access token.
        {
          Sid    = "AllowCognitoAdminUserOps"
          Effect = "Allow"
          Action = [
            "cognito-idp:AdminGetUser",
            "cognito-idp:AdminUserGlobalSignOut"
          ]
          Resource = [var.cognito_user_pool_arn]
        }
      ],
      # identity/* is required because SES also authorizes against the RECIPIENT identity
      # while the account is in sandbox; the FromAddress condition still pins the sender.
      var.ses_sender_email != "" ? [
        {
          Sid      = "AllowSesTransactionalSend"
          Effect   = "Allow"
          Action   = ["ses:SendEmail", "ses:SendRawEmail"]
          Resource = ["arn:aws:ses:*:*:identity/*"]
          Condition = {
            StringEquals = {
              "ses:FromAddress" = var.ses_sender_email
            }
          }
        }
      ] : [],
      length(var.dynamodb_table_arns) > 0 ? [
        {
          Sid    = "AllowDynamoDBCRUD"
          Effect = "Allow"
          Action = [
            "dynamodb:GetItem",
            "dynamodb:PutItem",
            "dynamodb:UpdateItem",
            "dynamodb:DeleteItem",
            "dynamodb:Query",
            "dynamodb:Scan",
            "dynamodb:BatchWriteItem",
            "dynamodb:BatchGetItem"
          ]
          Resource = var.dynamodb_table_arns
        }
      ] : []
    )
  })
}

resource "aws_iam_role_policy_attachment" "backend_ai_attachment" {
  role       = aws_iam_role.ecs_backend_task_role.name
  policy_arn = aws_iam_policy.backend_ai_and_data_policy.arn
}
