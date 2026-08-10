import json
from datetime import datetime, timezone
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import current_user
from app.models.form import Form, FormStatus, FormType, Question, Response, Answer
from app import db

bp = Blueprint('public', __name__)


@bp.route('/f/<int:form_id>', methods=['GET', 'POST'])
def view_form(form_id):
    form = Form.query.get_or_404(form_id)

    # ── Status check ───────────────────────────────────────────────────────────
    if form.status == FormStatus.ARCHIVED:
        return render_template('public/error.html',
                               message="This form has been archived and is no longer available."), 403
    if form.status == FormStatus.DRAFT:
        return render_template('public/error.html',
                               message="This form is not yet published."), 403
    if form.status == FormStatus.CLOSED:
        return render_template('public/error.html',
                               message="This form is closed and no longer accepting responses."), 403
    if form.status != FormStatus.ACTIVE:
        return render_template('public/error.html',
                               message="This form is not currently active."), 403

    # ── Deadline enforcement ───────────────────────────────────────────────────
    if form.deadline:
        deadline = form.deadline
        # Make deadline timezone-aware if it isn't
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > deadline:
            return render_template('public/error.html',
                                   message="This form's deadline has passed. No more submissions are accepted."), 403

    # ── Login requirement ──────────────────────────────────────────────────────
    if form.require_login and not current_user.is_authenticated:
        flash("You must be logged in to access this form.", "warning")
        return redirect(url_for('auth.login', next=request.url))

    # ── Password protection ────────────────────────────────────────────────────
    password_required = bool(form.access_password_hash)
    password_error = None

    if password_required:
        # Check if they've already passed via session cookie approach (query param)
        unlocked = request.args.get('unlocked') == '1'
        if request.method == 'GET' and not unlocked:
            return render_template('public/password.html', form=form)

        if request.method == 'POST' and 'form_password' in request.form:
            entered = request.form.get('form_password', '').strip()
            if entered != form.access_password_hash:
                password_error = "Incorrect password. Please try again."
                return render_template('public/password.html', form=form, error=password_error)
            # Correct password: redirect to unlocked version
            return redirect(url_for('public.view_form', form_id=form_id, unlocked='1'))

    # ── Handle form submission ─────────────────────────────────────────────────
    if request.method == 'POST' and 'form_password' not in request.form:
        resp = Response(
            form_id=form.id,
            respondent_id=current_user.id if current_user.is_authenticated else None
        )
        db.session.add(resp)
        db.session.flush()  # get resp.id before committing

        for question in form.questions:
            q_id = str(question.id)

            if question.type == 'checkboxes':
                # Multiple values for checkboxes — store as JSON list
                values = request.form.getlist(q_id)
                if values:
                    val = json.dumps(values)
                    db.session.add(Answer(response_id=resp.id, question_id=question.id, value=val))
            else:
                val = request.form.get(q_id, '').strip()
                if val:
                    db.session.add(Answer(response_id=resp.id, question_id=question.id, value=val))

        db.session.commit()

        # For polls with show_live_results enabled, redirect to results page
        if form.form_type == FormType.POLL and form.show_live_results:
            return redirect(url_for('public.poll_results', form_id=form.id))

        return render_template('public/success.html', form=form)

    return render_template('public/form.html', form=form)


@bp.route('/f/<int:form_id>/results')
def poll_results(form_id):
    """Show live poll results — publicly accessible after voting."""
    form = Form.query.get_or_404(form_id)

    if form.form_type != FormType.POLL:
        return redirect(url_for('public.view_form', form_id=form_id))

    # Build per-question answer distribution for charts
    results = []
    ordered_questions = sorted(form.questions, key=lambda q: q.order_index)
    total_responses = len(form.responses)

    for q in ordered_questions:
        from collections import Counter
        counts = Counter()
        for ans in q.answers:
            if ans.value:
                if q.type == 'checkboxes':
                    try:
                        vals = json.loads(ans.value)
                        for v in vals:
                            counts[v] += 1
                    except (json.JSONDecodeError, TypeError):
                        counts[ans.value] += 1
                else:
                    counts[ans.value] += 1

        option_labels = list(counts.keys())
        option_counts = list(counts.values())

        results.append({
            'id': q.id,
            'label': q.label,
            'type': q.type,
            'total': sum(option_counts),
            'labels': json.dumps(option_labels),
            'data': json.dumps(option_counts),
        })

    return render_template(
        'public/poll_results.html',
        form=form,
        results=results,
        total_responses=total_responses
    )
