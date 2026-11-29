output "app_id" {
  description = "Amplify App ID (set as GitHub Environment variable AMPLIFY_APP_ID)"
  value       = aws_amplify_app.web.id
}

output "branch_name" {
  description = "Amplify branch released by CI (GitHub Environment variable AMPLIFY_BRANCH_NAME)"
  value       = aws_amplify_branch.main.branch_name
}

output "default_domain" {
  description = "Amplify default domain (<branch>.<app_id>.amplifyapp.com)"
  value       = "${aws_amplify_branch.main.branch_name}.${aws_amplify_app.web.default_domain}"
}
