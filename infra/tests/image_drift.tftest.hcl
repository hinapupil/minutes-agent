mock_provider "google" {
  mock_resource "google_service_account" {
    defaults = {
      name  = "projects/test-project/serviceAccounts/test@developer.gserviceaccount.com"
      email = "test@test-project.iam.gserviceaccount.com"
    }
  }
}

variables {
  project_id                          = "test-project"
  gcs_bucket_name                     = "test-bucket"
  discord_channel_id                  = "0"
  discord_application_id              = "0"
  discord_public_key                  = "0"
  interactions_discord_application_id = "0"
  interactions_discord_public_key     = "0"
  discord_bot_token_secret_id         = "test"
  discord_webhook_url_secret_id       = "test"
  agent_api_token_secret_id           = "test"
}

run "deployed_by_ci" {
  variables {
    image_tag = "0123abc"
  }
}

run "terraform_keeps_ci_image" {
  assert {
    condition     = endswith(google_cloud_run_v2_service.agent.template[0].containers[0].image, ":0123abc")
    error_message = "agent image was reverted to ${google_cloud_run_v2_service.agent.template[0].containers[0].image}"
  }

  assert {
    condition     = endswith(google_cloud_run_v2_service.interactions.template[0].containers[0].image, ":0123abc")
    error_message = "interactions image was reverted to ${google_cloud_run_v2_service.interactions.template[0].containers[0].image}"
  }
}
