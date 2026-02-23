from ..utils.openai_client import chat_completion

async def decide_next_action(score, unit_title):
    prompt = (
        f"You are an adaptation agent. The learner scored {score} on a formative quiz for '{unit_title}'.\n"
        "Decide whether to: 'reinforce' (give alternative explanation), 'remedial' (go back to prerequisites), or 'progress' (next topic). "
        "Return a JSON object: {action: ..., reason: ...}"
    )
    messages = [{"role": "user", "content": prompt}]
    out = await chat_completion(messages, max_tokens=200)
    return out
