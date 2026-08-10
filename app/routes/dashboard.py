import io
import json
import copy
import qrcode
from datetime import datetime, timezone, timedelta
from collections import defaultdict
from flask import (Blueprint, render_template, Response as FlaskResponse,
                   send_file, url_for, request, jsonify, flash, redirect)
from flask_login import login_required, current_user
from app import db
from app.models.form import Form, FormType, FormStatus, Question, QuestionOption, Response, Answer
from app.services.export_service import export_responses_to_csv

bp = Blueprint('dashboard', __name__)


@bp.route('/')
@login_required
def index():
    forms = Form.query.filter_by(
        creator_id=current_user.id,
        form_type=FormType.STANDARD
    ).order_by(Form.created_at.desc()).all()

    polls = Form.query.filter_by(
        creator_id=current_user.id,
        form_type=FormType.POLL
    ).order_by(Form.created_at.desc()).all()

    return render_template(
        'dashboard/index.html',
        title='Dashboard',
        forms=forms,
        polls=polls
    )


@bp.route('/create/<form_type>', methods=['GET'])
@login_required
def create(form_type):
    if form_type not in ['standard', 'poll']:
        return "Invalid type", 400
    return render_template(
        'dashboard/builder.html',
        title=f'Create {form_type.title()}',
        form_type=form_type,
        form_data=None
    )


@bp.route('/edit/<int:form_id>', methods=['GET'])
@login_required
def edit(form_id):
    form = Form.query.get_or_404(form_id)
    if form.creator_id != current_user.id:
        return "Unauthorized", 403
    return render_template(
        'dashboard/builder.html',
        title=f'Edit \u2014 {form.title}',
        form_type=form.form_type.value,
        form_data=form
    )


@bp.route('/save', methods=['POST'])
@login_required
def save_form():
    data = request.get_json()

    form_id   = data.get('form_id')      # None when creating
    form_type = data.get('form_type', 'standard')
    status    = data.get('status', 'draft')

    # ── Find or create form ────────────────────────────────────────────────────
    if form_id:
        form = Form.query.get_or_404(form_id)
        if form.creator_id != current_user.id:
            return jsonify({'error': 'Unauthorized'}), 403
        # Delete each question object individually so SQLAlchemy's
        # cascade='all, delete-orphan' removes question_options first,
        # preventing the FK constraint error from MySQL.
        for q in Question.query.filter_by(form_id=form.id).all():
            db.session.delete(q)
        db.session.flush()
    else:
        form = Form(
            creator_id=current_user.id,
            form_type=FormType(form_type),
            title=(data.get('title') or 'Untitled Form').strip()
        )
        db.session.add(form)
        db.session.flush()  # get form.id

    # ── Update form fields ─────────────────────────────────────────────────────
    form.title         = (data.get('title') or 'Untitled Form').strip()
    form.description   = (data.get('description') or '').strip()
    form.status        = FormStatus(status)
    form.require_login = bool(data.get('require_login', False))
    form.theme         = data.get('theme', 'light')

    raw_deadline = data.get('deadline')
    if raw_deadline:
        try:
            form.deadline = datetime.fromisoformat(raw_deadline)
        except ValueError:
            form.deadline = None
    else:
        form.deadline = None

    # Save access password if provided (plain-text for now; can be hashed later)
    raw_password = data.get('access_password', '').strip()
    form.access_password_hash = raw_password if raw_password else None

    if form_type == 'poll':
        form.show_live_results = bool(data.get('show_live_results', True))

    db.session.flush()

    # ── Re-insert questions and options ────────────────────────────────────────
    for idx, q_data in enumerate(data.get('questions', [])):
        q = Question(
            form_id=form.id,
            label=q_data.get('label', 'Untitled Question').strip(),
            type=q_data.get('type', 'short_text'),
            is_required=bool(q_data.get('is_required', False)),
            order_index=idx
        )
        db.session.add(q)
        db.session.flush()  # get q.id for options

        if q.type in ['multiple_choice', 'checkboxes', 'dropdown']:
            for opt_idx, opt_val in enumerate(q_data.get('options', [])):
                if opt_val.strip():
                    db.session.add(QuestionOption(
                        question_id=q.id,
                        value=opt_val.strip(),
                        order_index=opt_idx
                    ))

    db.session.commit()
    label = 'published' if status == 'active' else 'saved as draft'
    flash(f'"{form.title}" has been {label} successfully!', 'success')
    return jsonify({'success': True, 'form_id': form.id})


@bp.route('/success/<int:form_id>')
@login_required
def success(form_id):
    form = Form.query.get_or_404(form_id)
    if form.creator_id != current_user.id:
        return "Unauthorized", 403
    return render_template('dashboard/published.html', form=form)


# ── Form Management Actions ────────────────────────────────────────────────────

@bp.route('/delete/<int:form_id>', methods=['POST'])
@login_required
def delete_form(form_id):
    """Permanently delete a form and all its data."""
    form = Form.query.get_or_404(form_id)
    if form.creator_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403
    title = form.title
    db.session.delete(form)
    db.session.commit()
    flash(f'"{title}" has been permanently deleted.', 'danger')
    return jsonify({'success': True})


@bp.route('/archive/<int:form_id>', methods=['POST'])
@login_required
def archive_form(form_id):
    """Toggle a form between archived and draft states."""
    form = Form.query.get_or_404(form_id)
    if form.creator_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403

    if form.status == FormStatus.ARCHIVED:
        form.status = FormStatus.DRAFT
        msg = f'"{form.title}" has been restored to Draft.'
        action = 'restored'
    else:
        form.status = FormStatus.ARCHIVED
        msg = f'"{form.title}" has been archived.'
        action = 'archived'

    db.session.commit()
    flash(msg, 'warning')
    return jsonify({'success': True, 'action': action})


@bp.route('/duplicate/<int:form_id>', methods=['POST'])
@login_required
def duplicate_form(form_id):
    """Create an exact copy of a form as a new draft."""
    original = Form.query.get_or_404(form_id)
    if original.creator_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403

    # Create the duplicate form
    new_form = Form(
        creator_id=current_user.id,
        title=f'Copy of {original.title}',
        description=original.description,
        form_type=original.form_type,
        status=FormStatus.DRAFT,          # Always start as draft
        require_login=original.require_login,
        theme=original.theme,
        show_live_results=original.show_live_results,
    )
    db.session.add(new_form)
    db.session.flush()

    # Deep-copy questions and their options
    for q in sorted(original.questions, key=lambda x: x.order_index):
        new_q = Question(
            form_id=new_form.id,
            label=q.label,
            type=q.type,
            is_required=q.is_required,
            order_index=q.order_index,
            description=q.description
        )
        db.session.add(new_q)
        db.session.flush()

        for opt in sorted(q.options, key=lambda x: x.order_index):
            db.session.add(QuestionOption(
                question_id=new_q.id,
                value=opt.value,
                order_index=opt.order_index
            ))

    db.session.commit()
    flash(f'"{original.title}" has been duplicated as a new draft.', 'info')
    return jsonify({'success': True, 'new_form_id': new_form.id})


# ── Analytics ─────────────────────────────────────────────────────────────────

@bp.route('/analytics/<int:form_id>')
@login_required
def analytics(form_id):
    form = Form.query.get_or_404(form_id)
    if form.creator_id != current_user.id:
        return "Unauthorized", 403

    # ── Build real response-over-time data (last 14 days) ─────────────────────
    today = datetime.now(timezone.utc).date()
    date_labels = [(today - timedelta(days=i)) for i in range(13, -1, -1)]
    date_counts = defaultdict(int)
    for resp in form.responses:
        # Handle both naive and timezone-aware datetimes
        resp_date = resp.submitted_at
        if resp_date.tzinfo is None:
            resp_date = resp_date.replace(tzinfo=timezone.utc)
        date_counts[resp_date.date()] += 1

    timeline_labels = [d.strftime('%b %d') for d in date_labels]
    timeline_data   = [date_counts.get(d, 0) for d in date_labels]

    # ── Build per-question answer distribution ────────────────────────────────
    question_stats = []
    ordered_questions = sorted(form.questions, key=lambda q: q.order_index)
    for q in ordered_questions:
        stat = {
            'id': q.id,
            'label': q.label,
            'type': q.type,
            'total_answers': len(q.answers),
            'distribution': {}
        }
        if q.type in ['multiple_choice', 'checkboxes', 'dropdown', 'rating']:
            counts = defaultdict(int)
            for ans in q.answers:
                if ans.value:
                    # Checkboxes store a JSON list
                    if q.type == 'checkboxes':
                        try:
                            vals = json.loads(ans.value)
                            for v in vals:
                                counts[v] += 1
                        except (json.JSONDecodeError, TypeError):
                            counts[ans.value] += 1
                    else:
                        counts[ans.value] += 1
            stat['distribution'] = dict(counts)
        question_stats.append(stat)

    return render_template(
        'dashboard/analytics.html',
        title=f'Analytics \u2014 {form.title}',
        form=form,
        timeline_labels=json.dumps(timeline_labels),
        timeline_data=json.dumps(timeline_data),
        question_stats=json.dumps(question_stats),
    )


@bp.route('/export/<int:form_id>')
@login_required
def export(form_id):
    form = Form.query.get_or_404(form_id)
    if form.creator_id != current_user.id:
        return "Unauthorized", 403

    csv_data = export_responses_to_csv(form_id)
    if csv_data is None:
        return "Form not found", 404

    return FlaskResponse(
        csv_data,
        mimetype="text/csv",
        headers={
            "Content-Disposition":
                f"attachment; filename=form_{form_id}_responses.csv"
        }
    )


@bp.route('/qr/<int:form_id>')
def generate_qr(form_id):
    form = Form.query.get_or_404(form_id)
    public_url = url_for('public.view_form', form_id=form.id, _external=True)
    img = qrcode.make(public_url)
    buf = io.BytesIO()
    img.save(buf)
    buf.seek(0)
    return send_file(buf, mimetype='image/png')
