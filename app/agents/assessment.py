from ..utils.openai_client import chat_completion

async def generate_diagnostic(unit_list, num_questions=5):
    prompt = (
        "You are an educational assessment generator. Given these units:\n"
        f"{unit_list}\n\n"
        "Create a short diagnostic quiz with 5 simple multiple-choice questions focused on foundational concepts. "
        "Return JSON array with question, choices (A-D) and answer key."
    )
    messages = [{"role": "system", "content": "You generate JSON only."}, {"role": "user", "content": prompt}]
    out = await chat_completion(messages, max_tokens=800)
    return out

async def evaluate_answers(questions_json, answers_json):
    prompt = (
        "You are an assessment grader. Given the quiz questions and the learner answers, return a JSON with score (0-100) "
        "and short feedback. Inputs:\n" + questions_json + "\nLearner Answers:\n" + answers_json
    )
    messages = [{"role": "user", "content": prompt}]
    out = await chat_completion(messages, max_tokens=400)
    return out
