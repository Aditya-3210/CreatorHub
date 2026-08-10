import unittest
from app import create_app, db
from app.models.user import User
from app.models.form import Form, FormType, FormStatus, Question, QuestionOption, Response, Answer
import json
import urllib.parse

class CreatorHubTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.client = self.app.test_client()
        
        with self.app.app_context():
            db.create_all()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def test_full_workflow(self):
        print("\n--- Starting Full Workflow Test ---")
        
        # 1. Register User
        print("1. Testing User Registration...")
        resp = self.client.post('/auth/register', data={
            'username': 'testuser',
            'email': 'test@example.com',
            'password': 'password123',
            'confirm_password': 'password123'
        }, follow_redirects=True)
        self.assertIn(b'Your account has been created', resp.data)
        
        # 2. Login User
        print("2. Testing User Login...")
        resp = self.client.post('/auth/login', data={
            'email': 'test@example.com',
            'password': 'password123'
        }, follow_redirects=True)
        self.assertIn(b'Dashboard', resp.data)
        
        # 3. Create Form via API
        print("3. Testing Form Creation...")
        form_payload = {
            'form_type': 'standard',
            'status': 'active',
            'title': 'Customer Feedback',
            'description': 'Please share your thoughts.',
            'require_login': False,
            'theme': 'light',
            'questions': [
                {
                    'label': 'What is your name?',
                    'type': 'short_text',
                    'is_required': True
                },
                {
                    'label': 'How satisfied are you?',
                    'type': 'multiple_choice',
                    'is_required': True,
                    'options': ['Very', 'Somewhat', 'Not at all']
                }
            ]
        }
        resp = self.client.post('/dashboard/save', json=form_payload)
        data = resp.get_json()
        self.assertTrue(data['success'])
        form_id = data['form_id']
        
        # 4. Submit Response as Anonymous
        print("4. Testing Anonymous Form Submission...")
        
        # Logout to be anonymous
        self.client.get('/auth/logout')
        
        with self.app.app_context():
            q1 = Question.query.filter_by(form_id=form_id, label='What is your name?').first()
            q2 = Question.query.filter_by(form_id=form_id, label='How satisfied are you?').first()
            q1_id = str(q1.id)
            q2_id = str(q2.id)
            
        resp = self.client.post(f'/f/{form_id}', data={
            q1_id: 'John Doe',
            q2_id: 'Very'
        }, follow_redirects=True)
        self.assertIn(b'Thank You', resp.data)
        
        # 5. Export CSV
        print("5. Testing CSV Export...")
        # Login again to export
        self.client.post('/auth/login', data={
            'email': 'test@example.com',
            'password': 'password123'
        })
        resp = self.client.get(f'/dashboard/export/{form_id}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.mimetype, 'text/csv')
        self.assertIn(b'John Doe', resp.data)
        self.assertIn(b'Very', resp.data)
        print("--- Workflow Test Passed Successfully ---")

if __name__ == '__main__':
    unittest.main()
