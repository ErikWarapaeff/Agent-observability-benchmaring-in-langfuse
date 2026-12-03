import os

os.environ["USE_STUB"] = "1"
os.environ.pop("LANGFUSE_PUBLIC_KEY", None)
os.environ.pop("LANGFUSE_SECRET_KEY", None)
os.environ.pop("LESSON_API_TOKEN", None)
