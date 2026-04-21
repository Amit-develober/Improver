import unittest
from app import app, db
from models import User, Goal, Task, DailyRating
from werkzeug.security import generate_password_hash
from datetime import datetime, timedelta, UTC

class SelfImproverTestCase(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.client = app.test_client()
        with app.app_context():
            db.create_all()
            
            # Create a test user
            user = User(
                email='test@example.com',
                password_hash=generate_password_hash('password')
            )
            db.session.add(user)
            db.session.commit()

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.drop_all()

    def login(self, email, password):
        return self.client.post('/login', data=dict(
            email=email,
            password=password
        ), follow_redirects=True)

    def test_signup(self):
        response = self.client.post('/signup', data=dict(
            email='new@example.com',
            password='password'
        ), follow_redirects=True)
        self.assertIn(b'Registration successful!', response.data)

    def test_login(self):
        response = self.login('test@example.com', 'password')
        self.assertIn(b'Dashboard', response.data)

    def test_create_goal(self):
        self.login('test@example.com', 'password')
        deadline = (datetime.now(UTC) + timedelta(days=30)).date().isoformat()
        response = self.client.post('/goals', data=dict(
            title='Test Goal',
            type='Monthly',
            deadline=deadline
        ), follow_redirects=True)
        self.assertIn(b'Goal created successfully!', response.data)
        
    def test_daily_rating_constraint(self):
        self.login('test@example.com', 'password')
        # Submit first rating
        self.client.post('/ratings', data=dict(rating=5), follow_redirects=True)
        # Submit second rating (should update)
        response = self.client.post('/ratings', data=dict(rating=3), follow_redirects=True)
        # Flask auto-escapes apostrophes in HTML, so check for the HTML entity
        self.assertIn(b'Today&#39;s rating updated!', response.data)
        
        with app.app_context():
            ratings_count = DailyRating.query.count()
            self.assertEqual(ratings_count, 1)

if __name__ == '__main__':
    unittest.main()
