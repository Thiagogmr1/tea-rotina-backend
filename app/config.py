from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    db_host: str
    db_port: int = 5432
    db_user: str
    db_password: str
    db_name: str
    jwt_secret_key: str
    jwt_expire_minutes: int = 1440

    # CORS: origens permitidas, separadas por vírgula.
    # Ex.: CORS_ORIGINS=https://painel.exemplo.com,https://app.exemplo.com
    cors_origins: str = ""
    # Em desenvolvimento libera qualquer porta de localhost (o Flutter Web
    # usa uma porta aleatória). Em produção, definir como false.
    cors_allow_localhost: bool = True

    @property
    def cors_origins_lista(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    class Config:
        env_file = ".env"

settings = Settings()