import os
import logging
import random
from flask import Flask, render_template, redirect, url_for, flash, request, jsonify
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, UTC, timedelta
from models import db, User, Goal, Task, DailyRating
from flask_wtf.csrf import CSRFProtect
from utils import (calculate_goal_stats, calculate_streak,
                   calculate_focus_score, get_weekly_report,
                   get_reality_feedback)

# ---------------------------------------------------------------------------
# LOGGING
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# APP FACTORY
# ---------------------------------------------------------------------------
app = Flask(__name__)

# --- Environment-driven config ---
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-key-very-long-and-random-1234567890')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///self_improver.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# --- Security settings ---
IS_PRODUCTION = os.environ.get('FLASK_ENV', 'production') == 'production'
app.config['DEBUG'] = not IS_PRODUCTION
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
if IS_PRODUCTION:
    app.config['SESSION_COOKIE_SECURE'] = True  # HTTPS only in production

# Fix for Render/Railway PostgreSQL URLs (they use postgres:// but SQLAlchemy needs postgresql://)
if app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgres://'):
    app.config['SQLALCHEMY_DATABASE_URI'] = app.config['SQLALCHEMY_DATABASE_URI'].replace(
        'postgres://', 'postgresql://', 1
    )

db.init_app(app)
csrf = CSRFProtect(app)
login_manager = LoginManager()
login_manager.login_view = 'login'
login_manager.login_message_category = 'error'
login_manager.init_app(app)

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# Initialize database
with app.app_context():
    db.create_all()
    logger.info('Database tables ensured.')

# ---------------------------------------------------------------------------
# MONITORING
# ---------------------------------------------------------------------------
@app.route('/health')
def health_check():
    return jsonify({'status': 'healthy', 'timestamp': datetime.now(UTC).isoformat()}), 200

# ---------------------------------------------------------------------------
# ERROR HANDLERS
# ---------------------------------------------------------------------------
@app.errorhandler(404)
def page_not_found(e):
    logger.warning('404 — %s %s', request.method, request.path)
    return render_template('404.html'), 404

@app.errorhandler(500)
def internal_server_error(e):
    logger.error('500 — %s %s — %s', request.method, request.path, e)
    return render_template('500.html'), 500

# ---------------------------------------------------------------------------
# AUTH ROUTES
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not email or not password:
            flash('Email and password are required.', 'error')
            return redirect(url_for('signup'))

        if len(password) < 6:
            flash('Password must be at least 6 characters.', 'error')
            return redirect(url_for('signup'))

        user = User.query.filter_by(email=email).first()
        if user:
            flash('Email already exists.', 'error')
            return redirect(url_for('signup'))

        new_user = User(
            email=email,
            password_hash=generate_password_hash(password)
        )
        db.session.add(new_user)
        db.session.commit()
        logger.info('New user registered: %s', email)

        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))

    return render_template('signup.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        remember = True if request.form.get('remember') else False

        user = User.query.filter_by(email=email).first()
        if not user or not check_password_hash(user.password_hash, password):
            flash('Please check your login details and try again.', 'error')
            logger.warning('Failed login attempt for: %s', email)
            return redirect(url_for('login'))

        login_user(user, remember=remember)
        logger.info('User logged in: %s', email)
        return redirect(url_for('dashboard'))

    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logger.info('User logged out: %s', current_user.email)
    logout_user()
    return redirect(url_for('index'))

# ---------------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------------
def get_motivation(user_id):
    """
    Logic for Daily Motivation Popup
    """
    quotes = [
        "Small steps lead to big changes.",
        "Your only limit is your mind.",
        "Discipline is doing what needs to be done, even if you don't want to.",
        "The best way to predict the future is to create it.",
        "Don't stop when you're tired. Stop when you're done."
    ]

    today = datetime.now(UTC).date()
    yesterday = today - timedelta(days=1)

    # Check yesterday's rating
    yesterday_rating = DailyRating.query.filter_by(user_id=user_id, date=yesterday).first()

    # Check streak
    all_ratings = DailyRating.query.filter_by(user_id=user_id).all()
    streak = calculate_streak(all_ratings)

    if yesterday_rating and yesterday_rating.rating <= 2:
        return "Yesterday wasn't great. Fix it today."
    elif streak >= 3:
        return f"You're on a {streak} day streak. Don't break it!"
    else:
        return random.choice(quotes)

# ---------------------------------------------------------------------------
# CORE FEATURE ROUTES
# ---------------------------------------------------------------------------

@app.route('/dashboard')
@login_required
def dashboard():
    today = datetime.now(UTC).date()

    # Stats
    total_goals = Goal.query.filter_by(user_id=current_user.id).count()
    tasks_today = Task.query.filter_by(user_id=current_user.id, date=today).all()
    completed_today = len([t for t in tasks_today if t.is_completed])
    pending_today = len(tasks_today) - completed_today

    ratings = DailyRating.query.filter_by(user_id=current_user.id).all()
    avg_rating = sum([r.rating for r in ratings]) / len(ratings) if ratings else 0
    streak = calculate_streak(ratings)

    # Goal Progress Bars
    goals = Goal.query.filter_by(user_id=current_user.id).limit(5).all()
    goal_stats = []
    for goal in goals:
        stats = calculate_goal_stats(goal)
        goal_stats.append({
            'title': goal.title,
            'progress': stats['progress_percentage'],
            'days_left': stats['days_remaining']
        })

    # --- Intelligence Features ---

    # 1. Focus Score
    all_tasks = Task.query.filter_by(user_id=current_user.id).all()
    completion_pct = (completed_today / len(tasks_today) * 100) if tasks_today else 0
    focus_data = calculate_focus_score(completion_pct, avg_rating)

    # 2. Weekly Report
    weekly_report = get_weekly_report(all_tasks, ratings)

    # 3. Reality Feedback
    recent_ratings = DailyRating.query.filter_by(user_id=current_user.id).order_by(DailyRating.date.desc()).limit(3).all()
    reality_feedback = get_reality_feedback(tasks_today, recent_ratings)

    # 4. Motivation Popup (Once per day)
    show_popup = False
    motivation_text = ""
    if current_user.last_popup_date != today:
        show_popup = True
        motivation_text = get_motivation(current_user.id)
        current_user.last_popup_date = today
        db.session.commit()

    return render_template('dashboard.html',
                           total_goals=total_goals,
                           completed_today=completed_today,
                           pending_today=pending_today,
                           avg_rating=round(avg_rating, 1),
                           streak=streak,
                           goal_stats=goal_stats,
                           focus_data=focus_data,
                           weekly_report=weekly_report,
                           reality_feedback=reality_feedback,
                           show_popup=show_popup,
                           motivation_text=motivation_text)

@app.route('/goals', methods=['GET', 'POST'])
@login_required
def goals():
    if request.method == 'POST':
        title = request.form.get('title')
        start_date_str = request.form.get('start_date') or datetime.now(UTC).date().isoformat()
        deadline_str = request.form.get('deadline')

        if not title or not deadline_str:
            flash('Title and deadline are required.', 'error')
            return redirect(url_for('goals'))

        try:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            deadline = datetime.strptime(deadline_str, '%Y-%m-%d').date()
            today = datetime.now(UTC).date()

            if start_date < today:
                flash('Start date cannot be in the past.', 'error')
                return redirect(url_for('goals'))
            
            if deadline < today:
                flash('Deadline cannot be in the past.', 'error')
                return redirect(url_for('goals'))

            if deadline < start_date:
                flash('Deadline cannot be before the start date.', 'error')
                return redirect(url_for('goals'))

            new_goal = Goal(
                user_id=current_user.id,
                title=title,
                start_date=start_date,
                deadline=deadline
            )
            db.session.add(new_goal)
            db.session.commit()
            flash('Goal created successfully!', 'success')
        except ValueError:
            flash('Invalid date format.', 'error')
        
        return redirect(url_for('goals'))

    user_goals = Goal.query.filter_by(user_id=current_user.id).order_by(Goal.deadline).all()
    enhanced_goals = []
    for g in user_goals:
        stats = calculate_goal_stats(g)
        enhanced_goals.append({
            'obj': g,
            'stats': stats
        })

    return render_template('goals.html', goals=enhanced_goals, today_str=datetime.now(UTC).date().isoformat())

@app.route('/tasks', methods=['GET', 'POST'])
@login_required
def tasks():
    if request.method == 'POST':
        task_name = request.form.get('task_name')
        goal_id_raw = request.form.get('goal_id')
        date_str = request.form.get('date') or datetime.now(UTC).date().isoformat()

        try:
            date = datetime.strptime(date_str, '%Y-%m-%d').date()
            today = datetime.now(UTC).date()

            if date < today:
                flash('Cannot schedule tasks for past dates.', 'error')
                return redirect(url_for('tasks'))

            goal_id = None
            if goal_id_raw:
                try:
                    goal_id = int(goal_id_raw)
                except ValueError:
                    flash('Invalid goal selection.', 'error')
                    return redirect(url_for('tasks'))

            new_task = Task(
                user_id=current_user.id,
                goal_id=goal_id,
                task_name=task_name,
                date=date
            )
            db.session.add(new_task)
            db.session.commit()
            flash('Task added!', 'success')
        except ValueError:
            flash('Invalid date format.', 'error')
            
        return redirect(url_for('tasks'))

    today = datetime.now(UTC).date()
    view_date_str = request.args.get('date') or today.isoformat()
    view_date = datetime.strptime(view_date_str, '%Y-%m-%d').date()

    user_tasks = Task.query.filter_by(user_id=current_user.id, date=view_date).all()
    user_goals = Goal.query.filter_by(user_id=current_user.id).all()

    return render_template('tasks.html', 
                           tasks=user_tasks, 
                           goals=user_goals, 
                           view_date=view_date,
                           today_str=today.isoformat())

@app.route('/toggle-task/<int:task_id>', methods=['POST'])
@login_required
def toggle_task(task_id):
    task = db.get_or_404(Task, task_id)
    if task.user_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403

    task.is_completed = not task.is_completed
    db.session.commit()
    return jsonify({'success': True, 'is_completed': task.is_completed})

@app.route('/ratings', methods=['GET', 'POST'])
@login_required
def ratings():
    today = datetime.now(UTC).date()

    if request.method == 'POST':
        rating_val = request.form.get('rating')

        # Check if already rated today
        existing = DailyRating.query.filter_by(user_id=current_user.id, date=today).first()
        if existing:
            existing.rating = int(rating_val)
            flash('Today\'s rating updated!', 'success')
        else:
            new_rating = DailyRating(
                user_id=current_user.id,
                rating=int(rating_val),
                date=today
            )
            db.session.add(new_rating)
            flash('Rating saved!', 'success')

        db.session.commit()
        return redirect(url_for('ratings'))

    user_ratings = DailyRating.query.filter_by(user_id=current_user.id).order_by(DailyRating.date.desc()).all()
    today_rating = DailyRating.query.filter_by(user_id=current_user.id, date=today).first()

    return render_template('ratings.html', ratings=user_ratings, today_rating=today_rating)

@app.route('/about')
def about():
    return render_template('about.html')

# ---------------------------------------------------------------------------
# ENTRY POINT
# ---------------------------------------------------------------------------
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=True)
