import os
import uuid

from pydantic import BaseModel

from app.llm import call_llm


class Answer(BaseModel):
    answer: str


def main() -> None:
    model = os.getenv("MODEL_WRITER")
    if not model:
        raise RuntimeError("Set MODEL_WRITER in .env before running the smoke test")

    answer = call_llm(
        "smoke",
        "You are a helpful assistant.",
        "What is the capital of India?",
        Answer,
        model,
        uuid.uuid4().hex[:8],
    )
    print(answer)


if __name__ == "__main__":
    main()