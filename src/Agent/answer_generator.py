from .ai_generator import generate_answer


def build_answer_prompt(question, job_title, company, job_description, candidate_summary):
    prompt = f"""You are helping a job applicant answer a question on a job application form.

Job title: {job_title}
Company: {company}

Job description (excerpt):
{job_description[:1000]}

Candidate background:
{candidate_summary}

Application question: "{question}"

Write a concise, professional, first-person answer (2-4 sentences) that directly answers this question, referencing specific, relevant details from the candidate's background where genuinely applicable. Do not invent facts, dates, companies, or experience not mentioned in the candidate background. Do not use generic filler phrases like "I am passionate about" without backing it up with something specific.

Answer:"""

    return prompt


ANSWER_MAX_TOKENS = 200


def generate_application_answer(question, job, candidate_summary, generate=generate_answer):
    """
    Generates a draft answer for an open-ended application question, using
    the job's context and the candidate's actual background. This is a
    DRAFT ONLY — always meant to be reviewed and edited by the human before
    it's ever submitted anywhere.
    """
    prompt = build_answer_prompt(
        question=question,
        job_title=job.get("title", ""),
        company=job.get("company", ""),
        job_description=job.get("description", ""),
        candidate_summary=candidate_summary
    )

    answer = generate(prompt, ANSWER_MAX_TOKENS)

    return answer

