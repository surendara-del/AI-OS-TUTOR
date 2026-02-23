from ..utils.openai_client import chat_completion

async def generate_feedback(quiz_questions, learner_answers, score):
    prompt = (
        "You are a feedback agent. Given quiz questions, learner answers, and score, produce concise personalized feedback "
        "with 3 improvement suggestions and 2 resources or tips. Return plain text.\n\n"
        "Questions:\n" + quiz_questions + "\nLearner Answers:\n" + learner_answers + f"\nScore: {score}"
    )
    messages = [{"role": "user", "content": prompt}]
    out = await chat_completion(messages, max_tokens=400)
    return out
