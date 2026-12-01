terraform {
  backend "s3" {
    # Same state bucket as the persistent and ephemeral stacks, separate key.
    # The key is what keeps this stack's lifecycle (apply/destroy on demand)
    # independent from the persistent stack's.
    bucket       = "dwh-terraform-state-persistent"
    key          = "aws/streaming/terraform.tfstate"
    region       = "us-east-2"
    use_lockfile = true
    encrypt      = true
  }
}
