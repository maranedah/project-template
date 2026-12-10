# Non-secret bootstrap inputs for the prod project. Secrets never go here.
project_id           = "FILL-prod-project-id"
env                  = "prod"
github_repository    = "FILL-owner/FILL-repo"
github_repository_id = "FILL" # gh api repos/<owner>/<repo> --jq .id
billing_account      = "FILL-BILLING-ACCOUNT-ID"
budget_amount        = 50
budget_currency      = "USD" # the billing account's currency
