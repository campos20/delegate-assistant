variable "account_id" {
  description = "The only AWS account this may be applied to"
  type        = string
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "monthly_budget_usd" {
  description = "Model spending per UTC month, for all users together"
  type        = number
  default     = 10
}

variable "user_daily_questions" {
  type    = number
  default = 20
}
