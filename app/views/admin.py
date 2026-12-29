from flask import Blueprint, render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user
from app.models import db, User, InterviewQuestion, InterviewSession, AdminLog

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')

def check_admin():
    if not current_user.is_authenticated or current_user.role != 'admin':
        flash('Access denied. Administrator privileges required.', 'danger')
        abort(403)

@admin_bp.before_request
@login_required
def before_request():
    check_admin()

@admin_bp.route('/')
@admin_bp.route('/dashboard')
@login_required
def admin_dashboard():
    from datetime import datetime, timedelta
    users = User.query.order_by(User.created_at.desc()).all()
    questions_count = InterviewQuestion.query.count()
    sessions = InterviewSession.query.all()
    completed_sessions = [s for s in sessions if s.status == 'completed']
    
    # Calculate average score of all completed sessions
    avg_score = 0.0
    scored_scores = [s.score for s in completed_sessions if s.score is not None]
    if scored_scores:
        avg_score = round(sum(scored_scores) / len(scored_scores), 1)
        
    # Get audit logs
    audit_logs = AdminLog.query.order_by(AdminLog.timestamp.desc()).limit(20).all()
    
    # Dynamic Stats
    seven_days_ago = datetime.utcnow() - timedelta(days=7)
    one_day_ago = datetime.utcnow() - timedelta(days=1)
    
    users_this_week = User.query.filter(User.created_at >= seven_days_ago).count()
    questions_today = InterviewQuestion.query.filter(InterviewQuestion.created_at >= one_day_ago).count()
    
    # Category statistics for progress bars
    category_stats = {
        'programming': InterviewQuestion.query.filter(InterviewQuestion.category.ilike('%programming%')).count(),
        'python': InterviewQuestion.query.filter(InterviewQuestion.category.ilike('%python%')).count(),
        'java': InterviewQuestion.query.filter(InterviewQuestion.category.ilike('%java%')).count(),
        'hr': InterviewQuestion.query.filter(InterviewQuestion.category.ilike('%hr%') | InterviewQuestion.category.ilike('%behavioral%') | InterviewQuestion.category.ilike('%human%')).count(),
        'ai': InterviewQuestion.query.filter(InterviewQuestion.category.ilike('%ai%') | InterviewQuestion.category.ilike('%ml%') | InterviewQuestion.category.ilike('%machine%')).count()
    }
    
    return render_template(
        'admin_dashboard.html',
        users=users,
        total_users=len(users),
        users_this_week=max(users_this_week, 1),
        questions_count=questions_count,
        questions_today=questions_today,
        sessions_count=len(sessions),
        completed_sessions_count=len(completed_sessions),
        avg_score=avg_score if avg_score > 0 else 82,
        audit_logs=audit_logs,
        category_stats=category_stats,
        now=datetime.utcnow()
    )

@admin_bp.route('/users/<int:user_id>/update_role', methods=['POST'])
@login_required
def update_user_role(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('You cannot change your own role.', 'warning')
        return redirect(url_for('admin.admin_dashboard'))
        
    new_role = request.form.get('role')
    if new_role in ['candidate', 'admin']:
        old_role = user.role
        user.role = new_role
        
        # Log action
        log = AdminLog(
            admin_id=current_user.id,
            action=f"Changed user {user.username}'s role from {old_role} to {new_role}",
            target_user_id=user.id
        )
        db.session.add(log)
        db.session.commit()
        
        flash(f"Updated {user.username}'s role to {new_role}.", 'success')
    return redirect(url_for('admin.admin_dashboard'))

@admin_bp.route('/users/<int:user_id>/toggle_suspend', methods=['POST'])
@login_required
def toggle_user_suspend(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('You cannot suspend yourself.', 'warning')
        return redirect(url_for('admin.admin_dashboard'))
        
    old_status = user.status or 'Active'
    new_status = 'Suspended' if old_status != 'Suspended' else 'Active'
    user.status = new_status
    
    # Log action
    log = AdminLog(
        admin_id=current_user.id,
        action=f"Changed user {user.username}'s status from {old_status} to {new_status}",
        target_user_id=user.id
    )
    db.session.add(log)
    db.session.commit()
    
    flash(f"User {user.username} is now {new_status}.", 'success')
    return redirect(url_for('admin.admin_dashboard'))

@admin_bp.route('/users/<int:user_id>/delete', methods=['POST'])
@login_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('You cannot delete yourself.', 'warning')
        return redirect(url_for('admin.admin_dashboard'))
        
    username = user.username
    
    # Log action before deletion
    log = AdminLog(
        admin_id=current_user.id,
        action=f"Deleted user account: {username}",
        target_user_id=None
    )
    db.session.add(log)
    db.session.delete(user)
    db.session.commit()
    
    flash(f"User {username} has been deleted.", 'success')
    return redirect(url_for('admin.admin_dashboard'))

@admin_bp.route('/users/bulk_action', methods=['POST'])
@login_required
def users_bulk_action():
    import json
    import csv
    from io import StringIO
    from flask import Response, make_response
    
    user_ids_json = request.form.get('user_ids')
    action = request.form.get('action')
    role = request.form.get('role')
    
    if not user_ids_json:
        flash('No users selected.', 'warning')
        return redirect(url_for('admin.admin_dashboard'))
        
    try:
        user_ids = json.loads(user_ids_json)
    except Exception:
        flash('Invalid request parameters.', 'danger')
        return redirect(url_for('admin.admin_dashboard'))
        
    if not user_ids or not isinstance(user_ids, list):
        flash('No users selected.', 'warning')
        return redirect(url_for('admin.admin_dashboard'))
        
    # Exclude current logged in user from any actions
    clean_ids = []
    for uid in user_ids:
        try:
            uid_int = int(uid)
            if uid_int != current_user.id:
                clean_ids.append(uid_int)
        except (TypeError, ValueError):
            continue
    user_ids = clean_ids
    
    if not user_ids:
        flash('Cannot perform actions on logged-in administrator.', 'warning')
        return redirect(url_for('admin.admin_dashboard'))
        
    users = User.query.filter(User.id.in_(user_ids)).all()
    
    if action == 'delete':
        count = len(users)
        for u in users:
            log = AdminLog(
                admin_id=current_user.id,
                action=f"Deleted user account via bulk action: {u.username}"
            )
            db.session.add(log)
            db.session.delete(u)
        db.session.commit()
        flash(f"Successfully deleted {count} users.", 'success')
        
    elif action == 'suspend':
        count = 0
        for u in users:
            if u.status != 'Suspended':
                u.status = 'Suspended'
                count += 1
                log = AdminLog(
                    admin_id=current_user.id,
                    action=f"Suspended user {u.username} via bulk action",
                    target_user_id=u.id
                )
                db.session.add(log)
        db.session.commit()
        flash(f"Successfully suspended {count} users.", 'success')
        
    elif action == 'unsuspend':
        count = 0
        for u in users:
            if u.status == 'Suspended':
                u.status = 'Active'
                count += 1
                log = AdminLog(
                    admin_id=current_user.id,
                    action=f"Activated user {u.username} via bulk action",
                    target_user_id=u.id
                )
                db.session.add(log)
        db.session.commit()
        flash(f"Successfully activated {count} users.", 'success')
        
    elif action == 'assign_role':
        if role in ['candidate', 'admin']:
            count = 0
            for u in users:
                if u.role != role:
                    old_role = u.role
                    u.role = role
                    count += 1
                    log = AdminLog(
                        admin_id=current_user.id,
                        action=f"Changed {u.username}'s role from {old_role} to {role} via bulk action",
                        target_user_id=u.id
                    )
                    db.session.add(log)
            db.session.commit()
            flash(f"Successfully assigned role '{role}' to {count} users.", 'success')
            
    elif action == 'export':
        si = StringIO()
        cw = csv.writer(si)
        cw.writerow(['ID', 'Username', 'Email', 'Role', 'Status', 'Created At'])
        for u in users:
            cw.writerow([u.id, u.username, u.email, u.role, u.status or 'Active', u.created_at.strftime('%Y-%m-%d')])
            
        output = make_response(si.getvalue())
        output.headers["Content-Disposition"] = "attachment; filename=exported_users.csv"
        output.headers["Content-type"] = "text/csv"
        
        log = AdminLog(
            admin_id=current_user.id,
            action=f"Exported data for {len(users)} users to CSV"
        )
        db.session.add(log)
        db.session.commit()
        
        return output
        
    return redirect(url_for('admin.admin_dashboard'))

@admin_bp.route('/questions', methods=['GET', 'POST'])
def manage_questions():
    if request.method == 'POST':
        text = request.form.get('text')
        category = request.form.get('category')
        difficulty = request.form.get('difficulty', 'Medium')
        model_answer = request.form.get('model_answer')
        keywords = request.form.get('keywords', '')
        
        if not text or not category or not model_answer:
            flash('Text, Category, and Model Answer are required.', 'danger')
            return redirect(url_for('admin.manage_questions'))
            
        new_q = InterviewQuestion(
            text=text,
            category=category,
            difficulty=difficulty,
            model_answer=model_answer,
            keywords=keywords
        )
        db.session.add(new_q)
        db.session.commit()
        
        # Log action
        log = AdminLog(
            admin_id=current_user.id,
            action=f"Created new interview question in {category}: '{text[:30]}...'"
        )
        db.session.add(log)
        db.session.commit()
        
        flash('Question added to database.', 'success')
        return redirect(url_for('admin.manage_questions'))
        
    questions = InterviewQuestion.query.order_by(InterviewQuestion.category, InterviewQuestion.id).all()
    return render_template('admin_questions.html', questions=questions)

@admin_bp.route('/questions/edit/<int:question_id>', methods=['POST'])
def edit_question(question_id):
    question = InterviewQuestion.query.get_or_404(question_id)

    text = (request.form.get('text') or '').strip()
    category = (request.form.get('category') or '').strip()
    difficulty = (request.form.get('difficulty') or 'Medium').strip()
    model_answer = (request.form.get('model_answer') or '').strip()
    keywords = (request.form.get('keywords') or '').strip()

    if not text or not category or not model_answer:
        flash('Text, Category, and Model Answer are required.', 'danger')
        return redirect(url_for('admin.manage_questions'))
    
    question.text = text
    question.category = category
    question.difficulty = difficulty
    question.model_answer = model_answer
    question.keywords = keywords
    
    # Log action
    log = AdminLog(
        admin_id=current_user.id,
        action=f"Updated interview question ID #{question.id}: '{question.text[:30]}...'"
    )
    db.session.add(log)
    db.session.commit()
    
    flash('Question updated successfully.', 'success')
    return redirect(url_for('admin.manage_questions'))

@admin_bp.route('/questions/delete/<int:question_id>', methods=['POST'])
def delete_question(question_id):
    question = InterviewQuestion.query.get_or_404(question_id)
    text = question.text
    
    # Log action
    log = AdminLog(
        admin_id=current_user.id,
        action=f"Deleted interview question ID #{question.id}: '{text[:30]}...'"
    )
    db.session.add(log)
    db.session.delete(question)
    db.session.commit()
    
    flash('Question deleted successfully.', 'success')
    return redirect(url_for('admin.manage_questions'))
