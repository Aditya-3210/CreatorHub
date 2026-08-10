from datetime import datetime, timezone
from app import db
import enum

class FormType(enum.Enum):
    STANDARD = 'standard'
    POLL = 'poll'

class FormStatus(enum.Enum):
    DRAFT = 'draft'
    ACTIVE = 'active'
    CLOSED = 'closed'
    ARCHIVED = 'archived'

class Form(db.Model):
    __tablename__ = 'forms'

    id = db.Column(db.Integer, primary_key=True)
    creator_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text)
    form_type = db.Column(db.Enum(FormType), default=FormType.STANDARD, nullable=False)
    status = db.Column(db.Enum(FormStatus), default=FormStatus.DRAFT, nullable=False)
    deadline = db.Column(db.DateTime)
    require_login = db.Column(db.Boolean, default=False)
    access_password_hash = db.Column(db.String(256))
    theme = db.Column(db.String(50), default='light')
    show_live_results = db.Column(db.Boolean, default=False) # Primarily for polls
    
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    creator = db.relationship('User', backref=db.backref('forms', lazy=True, cascade='all, delete-orphan'))
    questions = db.relationship('Question', backref='form', lazy=True, cascade='all, delete-orphan')
    responses = db.relationship('Response', backref='form', lazy=True, cascade='all, delete-orphan')

class Question(db.Model):
    __tablename__ = 'questions'

    id = db.Column(db.Integer, primary_key=True)
    form_id = db.Column(db.Integer, db.ForeignKey('forms.id'), nullable=False)
    type = db.Column(db.String(50), nullable=False) # short_text, multiple_choice, etc.
    label = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text)
    is_required = db.Column(db.Boolean, default=False)
    order_index = db.Column(db.Integer, nullable=False, default=0)
    
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    options = db.relationship('QuestionOption', backref='question', lazy=True, cascade='all, delete-orphan')

class QuestionOption(db.Model):
    __tablename__ = 'question_options'

    id = db.Column(db.Integer, primary_key=True)
    question_id = db.Column(db.Integer, db.ForeignKey('questions.id'), nullable=False)
    value = db.Column(db.String(255), nullable=False)
    order_index = db.Column(db.Integer, nullable=False, default=0)
    
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class Response(db.Model):
    __tablename__ = 'responses'

    id = db.Column(db.Integer, primary_key=True)
    form_id = db.Column(db.Integer, db.ForeignKey('forms.id'), nullable=False)
    respondent_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True) # Nullable for anonymous
    
    submitted_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    answers = db.relationship('Answer', backref='response', lazy=True, cascade='all, delete-orphan')
    respondent = db.relationship('User', backref=db.backref('responses', lazy=True))

class Answer(db.Model):
    __tablename__ = 'answers'

    id = db.Column(db.Integer, primary_key=True)
    response_id = db.Column(db.Integer, db.ForeignKey('responses.id'), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('questions.id'), nullable=False)
    value = db.Column(db.Text) # Text/JSON representation of the answer
    
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    question = db.relationship('Question', backref=db.backref('answers', lazy=True))
