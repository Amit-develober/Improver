from datetime import datetime, UTC, timedelta

def calculate_goal_stats(goal):
    """
    Calculates total days, days passed, days remaining, and progress percentage for a goal.
    """
    today = datetime.now(UTC).date()
    start_date = goal.start_date
    deadline = goal.deadline
    
    total_days = (deadline - start_date).days
    if total_days <= 0:
        total_days = 1  # Avoid division by zero
        
    days_passed = (today - start_date).days
    days_remaining = (deadline - today).days
    
    # Clamp values
    days_passed = max(0, min(days_passed, total_days))
    days_remaining = max(0, days_remaining)
    
    progress_percentage = (days_passed / total_days) * 100
    progress_percentage = min(100, max(0, progress_percentage))
    
    return {
        'total_days': total_days,
        'days_passed': days_passed,
        'days_remaining': days_remaining,
        'progress_percentage': round(progress_percentage, 1)
    }

def calculate_streak(ratings):
    """
    Calculates the current daily rating streak.
    """
    if not ratings:
        return 0
    
    # Sort ratings by date descending
    sorted_ratings = sorted(ratings, key=lambda x: x.date, reverse=True)
    
    streak = 0
    today = datetime.now(UTC).date()
    current_date = today
    
    # Check if there's a rating for today or yesterday to start the streak
    last_rating_date = sorted_ratings[0].date
    if (today - last_rating_date).days > 1:
        return 0
    
    for rating in sorted_ratings:
        if rating.date == current_date:
            streak += 1
            current_date -= timedelta(days=1)
        elif rating.date < current_date:
            break
            
    return streak

def calculate_focus_score(task_completion_pct, avg_rating):
    """
    Focus Score = (Task Completion % + (Average Rating * 20)) / 2
    """
    score = (task_completion_pct + (avg_rating * 20)) / 2
    
    label = "Needs Improvement"
    color = "danger"
    if score >= 85:
        label = "Excellent"
        color = "success"
    elif score >= 60:
        label = "Average"
        color = "warning"
        
    return {
        'score': round(score, 1),
        'label': label,
        'color': color
    }

def get_weekly_report(tasks, ratings):
    """
    Generates a performance report for the last 7 days.
    """
    today = datetime.now(UTC).date()
    seven_days_ago = today - timedelta(days=7)
    
    # Filter data
    week_tasks = [t for t in tasks if t.date >= seven_days_ago]
    week_ratings = [r for r in ratings if r.date >= seven_days_ago]
    
    if not week_tasks and not week_ratings:
        return None
        
    completed_count = len([t for t in week_tasks if t.is_completed])
    total_tasks = len(week_tasks)
    completion_pct = (completed_count / total_tasks * 100) if total_tasks > 0 else 0
    
    avg_rating = sum([r.rating for r in week_ratings]) / len(week_ratings) if week_ratings else 0
    
    best_day = max(week_ratings, key=lambda x: x.rating).date if week_ratings else None
    worst_day = min(week_ratings, key=lambda x: x.rating).date if week_ratings else None
    
    message = "Good work. Keep improving." if avg_rating >= 3 else "This week was below average. Improve consistency."
    
    return {
        'completion_pct': round(completion_pct, 1),
        'avg_rating': round(avg_rating, 1),
        'best_day': best_day.strftime('%b %d') if best_day else "N/A",
        'worst_day': worst_day.strftime('%b %d') if worst_day else "N/A",
        'message': message
    }

def get_reality_feedback(tasks_today, recent_ratings):
    """
    Shows honest feedback based on today's performance and recent trends.
    """
    completed_today = len([t for t in tasks_today if t.is_completed])
    total_today = len(tasks_today)
    completion_pct = (completed_today / total_today * 100) if total_today > 0 else 0
    
    messages = []
    
    if total_today == 0:
        # No feedback if no tasks planned? Or "Did nothing"?
        # Requirement says: If no tasks completed -> "You did nothing today. Fix this."
        # But if none are planned, maybe different. I'll stick to the rules.
        pass
    elif completed_today == 0:
        messages.append({'text': "You did nothing today. Fix this.", 'type': 'danger'})
    elif completion_pct < 50:
        messages.append({'text': "You are falling behind today.", 'type': 'warning'})
        
    # Rating dropping (last 3 days)
    if len(recent_ratings) >= 3:
        # sorted by date descending in app.py logic or here
        sorted_r = sorted(recent_ratings, key=lambda x: x.date, reverse=True)
        if sorted_r[0].rating < sorted_r[1].rating < sorted_r[2].rating:
            messages.append({'text': "Your performance is declining.", 'type': 'danger'})
            
    return messages
