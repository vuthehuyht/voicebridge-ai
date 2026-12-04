output "app_id" {
  description = "Amplify App ID (informational: CI looks the app up by name)"
  value       = aws_amplify_app.web.id
}

output "branch_name" {
  description = "Amplify branch CI deploys to (GitHub Environment variable AMPLIFY_BRANCH_NAME, default main)"
  value       = aws_amplify_branch.main.branch_name
}

output "default_domain" {
  description = "Amplify default domain (<branch>.<app_id>.amplifyapp.com)"
  value       = "${aws_amplify_branch.main.branch_name}.${aws_amplify_app.web.default_domain}"
}
