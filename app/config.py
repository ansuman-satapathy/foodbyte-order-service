from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    jwt_secret: str
    jwt_algorithm: str = "HS256"

    rabbitmq_url: str = "amqp://rabbit:rabbit_secret@localhost:5672/"

    restaurant_service_url: str = "http://localhost:8002"

    app_name: str = "foodbyte-order-service"

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False)


settings = Settings()
