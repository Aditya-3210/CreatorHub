import pandas as pd
import io
from app.models.form import Form

def export_responses_to_csv(form_id):
    form = Form.query.get(form_id)
    if not form:
        return None

    data = []
    for response in form.responses:
        row = {
            'Response ID': response.id,
            'Submitted At': response.submitted_at.strftime('%Y-%m-%d %H:%M:%S'),
            'Respondent ID': response.respondent_id if response.respondent_id else 'Anonymous'
        }
        for answer in response.answers:
            row[answer.question.label] = answer.value
        data.append(row)

    if not data:
        headers = ['Response ID', 'Submitted At', 'Respondent ID'] + [q.label for q in form.questions]
        df = pd.DataFrame(columns=headers)
    else:
        df = pd.DataFrame(data)

    output = io.StringIO()
    df.to_csv(output, index=False)
    return output.getvalue()
