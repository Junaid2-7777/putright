"""No test may reach a model provider, whatever key this computer holds. Set before putright is imported, because a .env file never overrides what is set."""
import os

os.environ["ADAPTION_API_KEY"] = "no-key-in-tests"
os.environ["PUTRIGHT_BASE_URL"] = "http://127.0.0.1:9/v1"
