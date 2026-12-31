from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_PREFIX = "NANOLAYER_"
DEFAULT_REPO = "mamanakis/nanolayer"


class NanolayerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix=ENV_PREFIX, extra="ignore")

    cli_location: str = ""
    propagate_cli_location: str = "1"
    force_cli_installation: str = ""
    repo: str = DEFAULT_REPO

    verbose: str = ""


ENV_CLI_LOCATION = f"{ENV_PREFIX}CLI_LOCATION"
ENV_PROPAGATE_CLI_LOCATION = f"{ENV_PREFIX}PROPAGATE_CLI_LOCATION"
ENV_FORCE_CLI_INSTALLATION = f"{ENV_PREFIX}FORCE_CLI_INSTALLATION"
ENV_REPO = f"{ENV_PREFIX}REPO"
ENV_VERBOSE = f"{ENV_PREFIX}VERBOSE"
