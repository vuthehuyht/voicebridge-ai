# Single Application Load Balancer
resource "aws_lb" "main" {
  name               = "${var.project_name}-${var.environment}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [var.security_group_id]
  subnets            = var.public_subnet_ids

  enable_deletion_protection = var.environment == "prod" ? true : false
  # Keep WebSocket connections alive across 60s+ idle intervals
  idle_timeout = 300

  tags = {
    Name        = "${var.project_name}-${var.environment}-alb"
    Environment = var.environment
  }
}

# Target Group: Backend (FastAPI + WebSocket Audio Ingest)
resource "aws_lb_target_group" "backend" {
  name        = "${var.project_name}-${var.environment}-tg-backend"
  port        = 8000
  protocol    = "HTTP"
  vpc_id      = var.vpc_id
  target_type = "ip"

  # 120s Deregistration Delay gives the container 2 minutes to complete speaking turns and send HANDOVER signals
  deregistration_delay = 120

  health_check {
    path                = "/api/v1/health"
    protocol            = "HTTP"
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-tg-backend"
    Environment = var.environment
  }
}

locals {
  # Only these prefixes reach the backend; everything else (internet scanners probing
  # /wp-content, /.env, /actuator, ...) is answered by the ALB without touching ECS.
  backend_path_patterns = ["/api/*", "/ws/*"]
  not_found_body        = jsonencode({ error = { code = "NOT_FOUND", message = "Not Found" } })
  # Rules attach to the listener that actually serves traffic.
  app_listener_arn = var.enable_https ? aws_lb_listener.https[0].arn : aws_lb_listener.http.arn
}

# HTTP Listener on port 80 (Redirects to HTTPS:443 when ACM cert is configured, else serves traffic)
resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.main.arn
  port              = 80
  protocol          = "HTTP"

  dynamic "default_action" {
    for_each = var.enable_https ? [1] : []
    content {
      type = "redirect"
      redirect {
        port        = "443"
        protocol    = "HTTPS"
        status_code = "HTTP_301"
      }
    }
  }

  dynamic "default_action" {
    for_each = var.enable_https ? [] : [1]
    content {
      type = "fixed-response"
      fixed_response {
        content_type = "application/json"
        message_body = local.not_found_body
        status_code  = "404"
      }
    }
  }
}

# HTTPS Listener on port 443 (Active when ACM certificate ARN is provided)
resource "aws_lb_listener" "https" {
  count             = var.enable_https ? 1 : 0
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.acm_certificate_arn

  default_action {
    type = "fixed-response"
    fixed_response {
      content_type = "application/json"
      message_body = local.not_found_body
      status_code  = "404"
    }
  }
}

# Path allow-list: REST API and WebSocket ingest/subscribe go to the FastAPI target group.
resource "aws_lb_listener_rule" "backend_paths" {
  listener_arn = local.app_listener_arn
  priority     = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend.arn
  }

  condition {
    path_pattern {
      values = local.backend_path_patterns
    }
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-backend-paths"
    Environment = var.environment
  }
}
