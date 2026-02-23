from ..utils.openai_client import chat_completion

async def generate_instruction(unit_title, cognitive_level):
    prompt = (
        f"You are an instructional designer. For the topic '{unit_title}', produce a concise instructional text "
        f"aligned to cognitive level {cognitive_level}. Include a short explanation, 2 examples, and 2 quick practice prompts. "
        "Return plain text." 
    )
    messages = [{"role": "user", "content": prompt}]
    out = await chat_completion(messages, max_tokens=800)
    return out
