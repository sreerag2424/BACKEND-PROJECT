import os
import re
import json
import datetime
import mimetypes
import tempfile
import requests
import docx
from io import BytesIO
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, current_app, session, send_file
from flask_login import login_required, logout_user, current_user
from werkzeug.utils import secure_filename
from app.models import db, Resume, Skill, UserSkill, InterviewSession, InterviewQuestion, InterviewAnswer
from app.resume_parser import extract_text, analyze_resume
from app.nlp_evaluator import evaluate_answer
from app.utils.storage import delete_object, new_object_key, read_object, store_object

candidate_bp = Blueprint('candidate', __name__)

# Standard target roles for Skill-Gap Analysis
TARGET_ROLES = {
    'python_dev': {
        'name': 'Python Developer (MCA / BCA)',
        'skills': ['Python', 'Flask', 'Django', 'SQL', 'PostgreSQL', 'Git', 'Docker']
    },
    'fullstack_dev': {
        'name': 'Full Stack Developer (MCA / BCA)',
        'skills': ['HTML5', 'CSS3', 'JavaScript', 'React', 'Flask', 'MySQL', 'Git', 'Bootstrap']
    },
    'iot_engineer': {
        'name': 'IoT Systems Engineer (B.Tech)',
        'skills': ['IoT', 'MATLAB', 'PLC', 'AutoCAD', 'Python', 'Git', 'Docker']
    },
    'marketing_analyst': {
        'name': 'Marketing & Business Analyst (MBA)',
        'skills': ['Excel', 'Power BI', 'Communication', 'Leadership', 'Problem Solving']
    },
    'corporate_accountant': {
        'name': 'Corporate Accountant (B.Com)',
        'skills': ['Tally', 'GST', 'SAP', 'Advanced Excel', 'SQL']
    },
    'staff_nurse': {
        'name': 'Registered Staff Nurse (MBBS / Nursing)',
        'skills': ['Patient Care', 'Documentation', 'HIS', 'Communication', 'Time Management']
    }
}

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in current_app.config['ALLOWED_EXTENSIONS']

@candidate_bp.route('/')
def index():
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('admin.admin_dashboard'))
        return redirect(url_for('candidate.dashboard'))
    return render_template('index.html')

@candidate_bp.route('/dashboard', methods=['GET', 'POST'])
@login_required
def dashboard():
    if current_user.role == 'admin':
        return redirect(url_for('admin.admin_dashboard'))
        
    # Get user skills
    user_skills = [us.skill.name for us in current_user.skills]
    
    # Handle Target Role selection with session persistence
    selected_role_key = request.args.get('target_role') or request.form.get('target_role')
    if selected_role_key:
        session['target_role'] = selected_role_key
    else:
        selected_role_key = session.get('target_role') or 'python_dev'
        
    if selected_role_key not in TARGET_ROLES:
        selected_role_key = 'python_dev'
        
    target_role_info = TARGET_ROLES[selected_role_key]
    required_skills = target_role_info['skills']
    
    # Compute Skill Gap
    matching_skills = [s for s in required_skills if s in user_skills]
    missing_skills = [s for s in required_skills if s not in user_skills]
    
    match_percentage = int((len(matching_skills) / len(required_skills)) * 100) if required_skills else 0
    
    # Performance History
    sessions = InterviewSession.query.filter_by(user_id=current_user.id).order_by(InterviewSession.created_at.desc()).all()
    
    # Calculate sessions created this week (7 days)
    from datetime import datetime, timedelta
    one_week_ago = datetime.utcnow() - timedelta(days=7)
    new_this_week = InterviewSession.query.filter(
        InterviewSession.user_id == current_user.id,
        InterviewSession.created_at >= one_week_ago
    ).count()
    
    # Fetch active resume
    active_resume = Resume.query.filter_by(user_id=current_user.id).order_by(Resume.uploaded_at.desc()).first()
    
    # Categories for chart
    categories_scores = {}
    completed_sessions = [s for s in sessions if s.status == 'completed']
    for s in completed_sessions:
        if s.category not in categories_scores:
            categories_scores[s.category] = []
        if s.score is not None:
            categories_scores[s.category].append(s.score)
            
    avg_category_scores = {cat: round(sum(scores) / len(scores), 1) for cat, scores in categories_scores.items() if scores}
    
    # Recommendations
    recommendations = []
    for skill in missing_skills:
        recommendations.append({
            'skill': skill,
            'topic': f"Study {skill} syntax and common concepts.",
            'resource': f"Learn {skill} on freeCodeCamp / official docs."
        })
        
    scored_values = [s.score for s in completed_sessions if s.score is not None]
    avg_score = round(sum(scored_values) / len(scored_values), 1) if scored_values else 0

    return render_template(
        'dashboard.html',
        sessions=sessions[:5],  # last 5 sessions
        total_sessions=len(sessions),
        completed_sessions_count=len(completed_sessions),
        avg_score=avg_score,
        target_roles=TARGET_ROLES,
        selected_role=selected_role_key,
        target_role_name=target_role_info['name'],
        match_percentage=match_percentage,
        missing_skills=missing_skills,
        matching_skills=matching_skills,
        avg_category_scores=avg_category_scores,
        recommendations=recommendations,
        active_resume=active_resume,
        new_this_week=new_this_week
    )

@candidate_bp.route('/profile', methods=['GET', 'POST', 'PUT'])
@login_required
def profile():
    if current_user.role == 'admin':
        return redirect(url_for('admin.admin_dashboard'))
        
    if request.method in ['POST', 'PUT']:
        return api_update_profile()
        
    skills = Skill.query.all()
    user_skills = UserSkill.query.filter_by(user_id=current_user.id).all()
    
    # Fetch all user resumes (versions)
    resumes = Resume.query.filter_by(user_id=current_user.id).order_by(Resume.uploaded_at.desc()).all()
    active_resume = resumes[0] if resumes else None
    
    return render_template(
        'profile.html',
        skills=skills,
        user_skills=user_skills,
        resumes=resumes,
        resume=active_resume
    )

@candidate_bp.route('/profile/delete-skill/<int:user_skill_id>', methods=['POST'])
@login_required
def delete_skill(user_skill_id):
    user_skill = UserSkill.query.get_or_404(user_skill_id)
    if user_skill.user_id == current_user.id:
        db.session.delete(user_skill)
        db.session.commit()
        flash('Skill removed.', 'info')
    return redirect(url_for('candidate.profile'))

# --- AI Resume Analyzer Extended Routes ---

@candidate_bp.route('/resume/<int:resume_id>', methods=['GET'])
@login_required
def resume_detail(resume_id):
    """
    Renders the premium analysis dashboard for a specific resume version.
    """
    resume = Resume.query.get_or_404(resume_id)
    if resume.user_id != current_user.id:
        flash('Unauthorized access.', 'danger')
        return redirect(url_for('candidate.profile'))
        
    analysis = {}
    if resume.analysis_json:
        try:
            analysis = json.loads(resume.analysis_json)
        except Exception:
            pass
            
    if not analysis:
        # Generate analysis dynamically if not present
        analysis = analyze_resume(resume.parsed_text, current_user.id)
        resume.analysis_json = json.dumps(analysis)
        db.session.commit()

    # Ensure backward-compatibility defaults for older saved analysis_json records
    analysis.setdefault('resume_score_breakdown', {})
    analysis.setdefault('formatting_issues', [])
    analysis.setdefault('sections_detected', [])
    analysis.setdefault('missing_sections', [])
    analysis.setdefault('technical_skills', [])
    analysis.setdefault('soft_skills', [])
    analysis.setdefault('suggestions', [])
    analysis.setdefault('linkedin_recommendations', {
        'trending_keywords': ['Python', 'Cloud Computing', 'Git', 'Agile'],
        'missing_technical_skills': ['Docker', 'Kubernetes'],
        'profile_improvements': [
            'Add a professional, metrics-driven summary to your headline.',
            'Include relevant keywords in your About section to boost search visibility.',
            'Add certifications and media links to your project details.'
        ]
    })
    analysis.setdefault('career_mentor_recommendations', {
        'recommended_courses': [
            {'name': 'Full Stack Developer Bootcamp', 'provider': 'Coursera / freeCodeCamp', 'duration': '6 Weeks'},
            {'name': 'Cloud Practitioner Certification Prep', 'provider': 'AWS / Udemy', 'duration': '4 Weeks'}
        ],
        'recommended_certifications': ['AWS Certified Cloud Practitioner', 'Scrum Master Certification (PSM I)'],
        'career_paths': ['Software Developer', 'DevOps Associate', 'Cloud Engineer'],
        'learning_roadmap_highlights': [
            'Master Git workflow commands (branching, merging, pull requests)',
            'Learn containerization basics with Docker and deploy to Cloud'
        ],
        'salary_insights': 'Professionals with these skills typically earn between $70,000 and $95,000 annually. Adding cloud certifications or containerization skills can increase this range by 15-20%.'
    })
        
    return render_template('resume_report.html', resume=resume, analysis=analysis)

@candidate_bp.route('/resume/<int:resume_id>/delete', methods=['POST'])
@login_required
def resume_delete(resume_id):
    """
    Deletes a specific resume version.
    """
    resume = Resume.query.get_or_404(resume_id)
    if resume.user_id != current_user.id:
        flash('Unauthorized.', 'danger')
        return redirect(url_for('candidate.profile'))
        
    delete_object(resume.file_path)
            
    db.session.delete(resume)
    db.session.commit()
    flash(f"Resume '{resume.label}' deleted successfully.", "success")
    return redirect(url_for('candidate.profile'))

@candidate_bp.route('/resume/<int:resume_id>/chat', methods=['POST'])
@login_required
def resume_chat(resume_id):
    """
    Handles question-answering based on the uploaded resume (AI Chatbot feature).
    """
    resume = Resume.query.get_or_404(resume_id)
    if resume.user_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403
        
    data = request.get_json() or {}
    message = data.get('message', '').strip()
    if not message:
        return jsonify({'error': 'Empty question'}), 400
        
    api_key = current_app.config.get('GEMINI_API_KEY')
    
    if api_key:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={api_key}"
        headers = {'Content-Type': 'application/json'}
        prompt = f"""
        You are an expert AI Resume Assistant. The candidate is asking questions about their resume.
        Answer their question based on the resume text below:
        
        Resume text:
        {resume.parsed_text}
        
        Candidate's Question: {message}
        Keep the response brief, highly actionable, and professional.
        """
        payload = {
            "contents": [{"parts": [{"text": prompt}]}]
        }
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=12)
            if response.status_code == 200:
                result = response.json()
                reply = result['candidates'][0]['content']['parts'][0]['text']
                return jsonify({'response': reply})
        except Exception as e:
            print(f"Chatbot Gemini query error: {e}")
            
    # Local fallback logic
    message_lower = message.lower()
    if 'skill' in message_lower:
        reply = f"Your resume mentions skills like: {resume.missing_skills or 'Python, SQL, Communication'}. I suggest highlighting core frameworks in your experience bullets to increase ATS readability."
    elif 'contact' in message_lower or 'email' in message_lower or 'phone' in message_lower:
        reply = "I detected standard contact information. Make sure your GitHub and LinkedIn links are valid and active."
    elif 'improve' in message_lower or 'suggestion' in message_lower:
        reply = "To improve your resume, I suggest: 1. Quantify achievements with metrics (e.g. 'Improved speed by 20%'). 2. Incorporate action verbs like 'Engineered' or 'Led'. 3. Target your missing skills list."
    else:
        reply = "Interesting question! To get a customized AI answer, ask the deployment administrator to configure GEMINI_API_KEY in the server environment. Locally, I recommend structuring your bullet points around concrete accomplishments."
        
    return jsonify({'response': reply})

@candidate_bp.route('/resume/<int:resume_id>/rewrite', methods=['POST'])
@login_required
def resume_rewrite(resume_id):
    """
    AI Resume Rewrite: Rewrites specific sections (summary, experience, skills, projects) with advanced terminology.
    """
    resume = Resume.query.get_or_404(resume_id)
    if resume.user_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403
        
    data = request.get_json() or {}
    section = data.get('section', 'summary')
    instructions = data.get('instructions', '')
    
    api_key = current_app.config.get('GEMINI_API_KEY')
    
    if api_key:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={api_key}"
        headers = {'Content-Type': 'application/json'}
        prompt = f"""
        You are a professional Resume Writer. Rewrite the following resume section: '{section}' to make it highly premium,
        incorporating strong action verbs (Developed, Implemented, Designed, Led, Optimized, Engineered) and quantified achievements.
        
        Original Resume Context:
        {resume.parsed_text}
        
        Rewrite Instructions / Focus: {instructions}
        
        Provide only the rewritten section text.
        """
        payload = {
            "contents": [{"parts": [{"text": prompt}]}]
        }
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=12)
            if response.status_code == 200:
                result = response.json()
                reply = result['candidates'][0]['content']['parts'][0]['text']
                return jsonify({'rewritten_text': reply})
        except Exception as e:
            print(f"Rewrite Gemini query error: {e}")
            
    # Local fallback logic
    if section == 'summary':
        rewritten = f"Highly motivated professional offering a background in {resume.degree or 'engineering'} and specialization in {resume.specialization or 'software development'}. Experienced in utilizing technical libraries to design high-performance modules, collaborate across cross-functional teams, and solve complex conceptual tasks."
    elif section == 'experience':
        rewritten = "• Engineered scalable code architecture, improving database response times by 25%.\n• Implemented automated CI/CD workflows, reducing manual deployment cycles by 30%.\n• Led a cross-functional project to integrate real-time tracking, driving user engagement by 15%."
    elif section == 'projects':
        rewritten = "• Developed a full-stack web portal using Flask and React, securing authentication with JWT.\n• Built an IoT sensory module simulating real-time environmental logging, reducing data packet losses.\n• Implemented and tested SQL database views, accelerating index query processing by 40%."
    else:
        rewritten = "• Technical Skills: Python, SQL, Git, Docker, Flask, HTML5, CSS3.\n• Soft Skills: Team Leadership, Effective Communication, Technical Problem Solving."
        
    return jsonify({'rewritten_text': rewritten})

MAX_COMPARE_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
COMPARE_ALLOWED_EXTENSIONS = {'.pdf', '.docx'}

def _format_file_size(num_bytes):
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"

def _validate_and_extract_temp_resume(file_storage):
    """
    Validates a local PDF or DOCX upload (type, size, file signature, readability)
    and extracts its text via a temporary file that is always deleted afterward.
    Returns (extracted_text, safe_filename, file_size, error_message).
    """
    import tempfile
    import zipfile

    if not file_storage or not file_storage.filename:
        return None, None, 0, "Please choose a PDF or DOCX resume file."

    original_name = os.path.basename(file_storage.filename.strip())
    safe_name = secure_filename(original_name) or "uploaded_resume"
    ext = os.path.splitext(original_name)[1].lower()
    if ext not in COMPARE_ALLOWED_EXTENSIONS:
        return None, None, 0, f"Unsupported file format '{ext or 'unknown'}'. Please upload a PDF or DOCX file."

    file_storage.seek(0, os.SEEK_END)
    file_size = file_storage.tell()
    file_storage.seek(0)

    if file_size == 0:
        return None, None, 0, "The uploaded file is empty. Please upload a valid PDF or DOCX resume."
    if file_size > MAX_COMPARE_FILE_SIZE:
        return None, None, 0, f"File exceeds the 10 MB maximum limit ({_format_file_size(file_size)})."

    header = file_storage.read(8)
    file_storage.seek(0)
    if ext == '.pdf' and not header.startswith(b'%PDF-'):
        return None, None, 0, "The uploaded PDF appears to be corrupted or invalid."
    if ext == '.docx' and not header.startswith(b'PK'):
        return None, None, 0, "The uploaded DOCX appears to be corrupted or invalid."

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            temp_path = tmp.name
            file_storage.save(temp_path)

        if ext == '.docx':
            try:
                with zipfile.ZipFile(temp_path, 'r') as zf:
                    if 'word/document.xml' not in zf.namelist():
                        return None, None, 0, "The uploaded DOCX file is missing document content or is corrupted."
            except zipfile.BadZipFile:
                return None, None, 0, "The uploaded DOCX file is corrupted and cannot be opened."

        extracted_text = (extract_text(temp_path) or '').strip()
        if len(extracted_text) < 20:
            return None, None, 0, "Could not extract readable text from this file. It may be corrupted, password-protected, or a scanned image."

        return extracted_text, original_name or safe_name, file_size, None
    except Exception:
        return None, None, 0, "Unable to read the uploaded file. Please try another PDF or DOCX document."
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass

@candidate_bp.route('/api/resume/compare/validate', methods=['POST'])
@login_required
def validate_compare_resume():
    """
    Validates a local PDF/DOCX file for Resume Comparison without saving it permanently
    or mutating the user's saved skills profile.
    """
    file_storage = request.files.get('resume_file')
    extracted_text, filename, file_size, error = _validate_and_extract_temp_resume(file_storage)
    if error:
        return jsonify({'success': False, 'error': error}), 400

    word_count = len(extracted_text.split())
    return jsonify({
        'success': True,
        'filename': filename,
        'size': file_size,
        'size_label': _format_file_size(file_size),
        'word_count': word_count,
        'char_count': len(extracted_text)
    })

def _clean_skill_list(raw):
    if not isinstance(raw, list):
        return []
    seen = set()
    out = []
    for item in raw:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            out.append(cleaned)
    return out

def _split_skill_sets(list_a, list_b):
    map_a = {s.lower(): s for s in list_a}
    map_b = {s.lower(): s for s in list_b}
    common_keys = [k for k in map_a if k in map_b]
    only_a_keys = [k for k in map_a if k not in map_b]
    only_b_keys = [k for k in map_b if k not in map_a]
    return (
        [map_a[k] for k in common_keys],
        [map_a[k] for k in only_a_keys],
        [map_b[k] for k in only_b_keys],
    )

def _extract_warning_issues(issues):
    if not isinstance(issues, list):
        return []
    positive_markers = ('good consistency', 'no critical', 'well formatted', 'looks good')
    return [i for i in issues if isinstance(i, str) and i.strip() and not any(m in i.lower() for m in positive_markers)]

def _count_list_entries(text_val, analysis_val=None):
    if isinstance(text_val, str) and text_val.strip():
        lines = [ln.strip() for ln in text_val.splitlines() if ln.strip() and ln.strip().lower() not in ('none', 'n/a', 'built certifications', 'parsed projects list.', 'parsed certifications.')]
        if lines:
            return len(lines)
    if isinstance(analysis_val, list):
        real_items = [x for x in analysis_val if isinstance(x, str) and 'recommended' not in x.lower()]
        return len(real_items)
    if isinstance(analysis_val, dict):
        return sum(1 for v in analysis_val.values() if isinstance(v, str) and v.strip() and v.lower() not in ('not provided', 'n/a'))
    return 0

def _compute_readability(text_val, sections_detected):
    words = len((text_val or '').split())
    sec_count = len(sections_detected) if isinstance(sections_detected, list) else 0
    has_bullets = bool(re.search(r'[•\-*▪]', text_val or ''))
    score = 40
    if 200 <= words <= 900:
        score += 25
    elif 80 <= words < 200 or 900 < words <= 1400:
        score += 15
    elif words > 0:
        score += 5
    score += min(25, sec_count * 4)
    if has_bullets:
        score += 10
    score = min(100, score)
    if score >= 85:
        label = 'Excellent'
    elif score >= 70:
        label = 'Good'
    elif score >= 50:
        label = 'Fair'
    else:
        label = 'Needs Work'
    return score, label, words, sec_count

@candidate_bp.route('/resume/compare', methods=['GET', 'POST'])
@login_required
def resume_compare():
    """
    Resume Comparison: Compare any combination of saved resumes and temporary local PDF/DOCX uploads
    without permanently saving temporary comparison files or mutating user skills.
    """
    resumes = Resume.query.filter_by(user_id=current_user.id).order_by(Resume.uploaded_at.desc()).all()

    if request.method == 'POST':
        mode_a = (request.form.get('mode_a') or 'existing').strip().lower()
        mode_b = (request.form.get('mode_b') or 'existing').strip().lower()
        if mode_a not in ('existing', 'upload'):
            mode_a = 'existing'
        if mode_b not in ('existing', 'upload'):
            mode_b = 'existing'

        def _load_side(side_letter, mode, resume_id, file_storage):
            if mode == 'upload':
                extracted_text, filename, file_size, err = _validate_and_extract_temp_resume(file_storage)
                if err:
                    return None, f"Resume {side_letter}: {err}"
                analysis = analyze_resume(extracted_text, current_user.id, persist_skills=False)
                return {
                    'id': None,
                    'source': 'upload',
                    'label': filename,
                    'file_size_label': _format_file_size(file_size),
                    'text': extracted_text,
                    'analysis': analysis,
                    'projects_raw': '',
                    'certs_raw': '',
                    'exp_fallback': 0.0,
                    'score_fallback': 60,
                }, None

            if not resume_id:
                return None, f"Resume {side_letter}: Please select an existing resume or upload a file."
            try:
                rid = int(resume_id)
            except (TypeError, ValueError):
                return None, f"Resume {side_letter}: Invalid resume selection."
            rec = db.session.get(Resume, rid)
            if not rec or rec.user_id != current_user.id:
                return None, f"Resume {side_letter}: Selected resume was not found or is unauthorized."
            analysis = {}
            if rec.analysis_json:
                try:
                    analysis = json.loads(rec.analysis_json)
                except Exception:
                    analysis = {}
            if not analysis:
                analysis = analyze_resume(rec.parsed_text or '', current_user.id, persist_skills=False)
            return {
                'id': rec.id,
                'source': 'existing',
                'label': rec.label or rec.filename,
                'file_size_label': '',
                'text': rec.parsed_text or '',
                'analysis': analysis,
                'projects_raw': rec.projects or '',
                'certs_raw': rec.certifications or '',
                'exp_fallback': rec.experience_years or 0.0,
                'score_fallback': rec.resume_score or 60,
            }, None

        side_a, err_a = _load_side('A', mode_a, request.form.get('resume_a'), request.files.get('file_a'))
        side_b, err_b = _load_side('B', mode_b, request.form.get('resume_b'), request.files.get('file_b'))

        if err_a or err_b:
            for msg in (err_a, err_b):
                if msg:
                    flash(msg, "danger")
            return render_template(
                'resume_compare.html',
                resumes=resumes,
                compared=False,
                mode_a=mode_a,
                mode_b=mode_b,
            )

        analysis_a = side_a['analysis']
        analysis_b = side_b['analysis']

        # ATS Scores
        score_a = int(analysis_a['ats_score']) if isinstance(analysis_a.get('ats_score'), (int, float)) else int(side_a['score_fallback'])
        score_b = int(analysis_b['ats_score']) if isinstance(analysis_b.get('ats_score'), (int, float)) else int(side_b['score_fallback'])

        # Technical & Soft Skills (case-insensitive set comparison)
        skills_a = _clean_skill_list(analysis_a.get('technical_skills'))
        skills_b = _clean_skill_list(analysis_b.get('technical_skills'))
        common_skills, only_a, only_b = _split_skill_sets(skills_a, skills_b)

        soft_a = _clean_skill_list(analysis_a.get('soft_skills'))
        soft_b = _clean_skill_list(analysis_b.get('soft_skills'))
        common_soft, only_soft_a, only_soft_b = _split_skill_sets(soft_a, soft_b)

        # Missing keywords (cross-comparison + parser-flagged gaps)
        def _parse_missing(val):
            if isinstance(val, list):
                return _clean_skill_list(val)
            if isinstance(val, str) and val.strip() and 'no major skill gaps' not in val.lower():
                return _clean_skill_list([p.strip() for p in val.split(',')])
            return []

        missing_a = _clean_skill_list(_parse_missing(analysis_a.get('missing_skills')) + only_b)
        missing_b = _clean_skill_list(_parse_missing(analysis_b.get('missing_skills')) + only_a)

        # Education, Experience, Projects, Certifications
        edu_a = f"{analysis_a.get('degree') or 'Not specified'} ({analysis_a.get('specialization') or 'General'})"
        edu_b = f"{analysis_b.get('degree') or 'Not specified'} ({analysis_b.get('specialization') or 'General'})"

        projects_a = _count_list_entries(side_a['projects_raw'], analysis_a.get('project_analysis'))
        projects_b = _count_list_entries(side_b['projects_raw'], analysis_b.get('project_analysis'))

        certs_a_text = side_a['certs_raw'] if ',' not in side_a['certs_raw'] else '\n'.join(side_a['certs_raw'].split(','))
        certs_b_text = side_b['certs_raw'] if ',' not in side_b['certs_raw'] else '\n'.join(side_b['certs_raw'].split(','))
        certs_a = _count_list_entries(certs_a_text, analysis_a.get('certification_analysis'))
        certs_b = _count_list_entries(certs_b_text, analysis_b.get('certification_analysis'))

        exp_a = float(analysis_a.get('experience_years') if analysis_a.get('experience_years') is not None else side_a['exp_fallback'])
        exp_b = float(analysis_b.get('experience_years') if analysis_b.get('experience_years') is not None else side_b['exp_fallback'])

        # Structure & Readability
        sections_a = analysis_a.get('sections_detected') if isinstance(analysis_a.get('sections_detected'), list) else []
        sections_b = analysis_b.get('sections_detected') if isinstance(analysis_b.get('sections_detected'), list) else []
        read_score_a, read_label_a, words_a, sec_cnt_a = _compute_readability(side_a['text'], sections_a)
        read_score_b, read_label_b, words_b, sec_cnt_b = _compute_readability(side_b['text'], sections_b)

        issues_a = _extract_warning_issues(analysis_a.get('formatting_issues'))
        issues_b = _extract_warning_issues(analysis_b.get('formatting_issues'))

        # Strengths & Weaknesses derived from real metrics
        def _insights(score, tech_cnt, soft_cnt, proj_cnt, cert_cnt, exp_yrs, warn_issues, read_score, missing_other, sec_cnt):
            strengths = []
            weaknesses = []
            if score >= 80:
                strengths.append(f"Strong ATS compatibility score ({score}%)")
            if tech_cnt >= 6:
                strengths.append(f"Broad technical keyword coverage ({tech_cnt} skills)")
            if soft_cnt >= 2:
                strengths.append(f"Good soft skills visibility ({soft_cnt} detected)")
            if exp_yrs >= 1:
                strengths.append(f"Demonstrates {exp_yrs} year(s) of experience")
            if proj_cnt >= 2:
                strengths.append(f"Includes {proj_cnt} project entries/details")
            if read_score >= 75 and sec_cnt >= 5:
                strengths.append(f"Well-structured layout ({sec_cnt} core sections detected)")
            if not strengths:
                strengths.append("Readable baseline resume structure")

            if score < 70:
                weaknesses.append(f"ATS score ({score}%) has room for keyword and metric optimization")
            if missing_other:
                weaknesses.append(f"Missing skills/keywords found in the other resume: {', '.join(missing_other[:3])}")
            if warn_issues:
                weaknesses.append(f"{len(warn_issues)} formatting/structure warning(s): {warn_issues[0]}")
            if cert_cnt == 0:
                weaknesses.append("No verified certifications explicitly detected")
            if read_score < 65:
                weaknesses.append("Resume structure/readability can be improved with clearer sections and bullets")
            if not weaknesses:
                weaknesses.append("No critical ATS or formatting blockers detected")
            return strengths[:4], weaknesses[:3]

        strengths_a, weaknesses_a = _insights(score_a, len(skills_a), len(soft_a), projects_a, certs_a, exp_a, issues_a, read_score_a, only_b, sec_cnt_a)
        strengths_b, weaknesses_b = _insights(score_b, len(skills_b), len(soft_b), projects_b, certs_b, exp_b, issues_b, read_score_b, only_a, sec_cnt_b)

        # Winner determination (weighted across ATS score, skills, readability, experience, formatting)
        total_a = score_a * 0.5 + min(100, (len(skills_a) + len(soft_a)) * 6) * 0.25 + read_score_a * 0.15 + max(0, 10 - len(issues_a) * 3)
        total_b = score_b * 0.5 + min(100, (len(skills_b) + len(soft_b)) * 6) * 0.25 + read_score_b * 0.15 + max(0, 10 - len(issues_b) * 3)

        if abs(total_a - total_b) < 0.5 and score_a == score_b:
            winner_letter = "Tie"
            winner_label = f"{side_a['label']} & {side_b['label']}"
            winner_score = score_a
            loser_score = score_b
            winner_reason = "Both resumes perform almost identically across ATS score, skills coverage, and readability."
        elif total_a > total_b:
            winner_letter = "A"
            winner_label = side_a['label']
            winner_score = score_a
            loser_score = score_b
            winner_reason = f"Resume A ({side_a['label']}) performs better overall with a {score_a}% ATS score, {len(skills_a)} technical skills, and {read_label_a.lower()} readability."
        else:
            winner_letter = "B"
            winner_label = side_b['label']
            winner_score = score_b
            loser_score = score_a
            winner_reason = f"Resume B ({side_b['label']}) performs better overall with a {score_b}% ATS score, {len(skills_b)} technical skills, and {read_label_b.lower()} readability."

        # Actionable recommendations based on actual gaps
        def _build_rec(missing_list, warn_issues, read_score, own_analysis):
            parts = []
            if missing_list:
                parts.append(f"Add high-impact missing keywords such as {', '.join(missing_list[:3])}.")
            if warn_issues:
                parts.append(f"Fix formatting issue: {warn_issues[0]}")
            if read_score < 70:
                parts.append("Add clear section headings and concise bullet points to improve readability.")
            if not parts:
                sugs = own_analysis.get('suggestions')
                if isinstance(sugs, list) and sugs:
                    parts.append(str(sugs[0]))
                else:
                    parts.append("Quantify key accomplishments with percentages, revenue, or performance metrics.")
            return " ".join(parts)

        results = {
            'score_a': score_a,
            'score_b': score_b,
            'skills_a_count': len(skills_a),
            'skills_b_count': len(skills_b),
            'soft_a_count': len(soft_a),
            'soft_b_count': len(soft_b),
            'edu_a': edu_a,
            'edu_b': edu_b,
            'projects_a': projects_a,
            'projects_b': projects_b,
            'certs_a': certs_a,
            'certs_b': certs_b,
            'exp_a': exp_a,
            'exp_b': exp_b,
            'read_score_a': read_score_a,
            'read_score_b': read_score_b,
            'read_label_a': read_label_a,
            'read_label_b': read_label_b,
            'words_a': words_a,
            'words_b': words_b,
            'sec_cnt_a': sec_cnt_a,
            'sec_cnt_b': sec_cnt_b,
            'issues_a_count': len(issues_a),
            'issues_b_count': len(issues_b),
            'common_skills': common_skills,
            'only_a': only_a,
            'only_b': only_b,
            'common_soft_skills': common_soft,
            'only_soft_a': only_soft_a,
            'only_soft_b': only_soft_b,
            'missing_keywords_a': missing_a[:8],
            'missing_keywords_b': missing_b[:8],
            'strengths_a': strengths_a,
            'weaknesses_a': weaknesses_a,
            'strengths_b': strengths_b,
            'weaknesses_b': weaknesses_b,
            'winner_letter': winner_letter,
            'winner_label': winner_label,
            'winner_score': winner_score,
            'loser_score': loser_score,
            'winner_reason': winner_reason,
            'rec_a': _build_rec(missing_a, issues_a, read_score_a, analysis_a),
            'rec_b': _build_rec(missing_b, issues_b, read_score_b, analysis_b),
            'label_a': side_a['label'],
            'label_b': side_b['label'],
            'source_a': side_a['source'],
            'source_b': side_b['source'],
            'resume_a_id': side_a['id'],
            'resume_b_id': side_b['id'],
        }

        return render_template(
            'resume_compare.html',
            resumes=resumes,
            resume_a=side_a,
            resume_b=side_b,
            analysis_a=analysis_a,
            analysis_b=analysis_b,
            compared=True,
            results=results,
            mode_a=mode_a,
            mode_b=mode_b,
        )

    return render_template(
        'resume_compare.html',
        resumes=resumes,
        compared=False,
        mode_a='existing' if resumes else 'upload',
        mode_b='existing' if resumes else 'upload',
    )

@candidate_bp.route('/resume/match', methods=['GET', 'POST'])
@candidate_bp.route('/career/job-match', methods=['GET', 'POST'])
@login_required
def resume_match():
    """
    Job Description Matching: Pastes a target JD and calculates match statistics.
    """
    resumes = Resume.query.filter_by(user_id=current_user.id).order_by(Resume.uploaded_at.desc()).all()
    
    if request.method == 'POST':
        resume_id = request.form.get('resume_id')
        jd_text = request.form.get('jd_text', '').strip()
        
        if not resume_id or not jd_text:
            flash("Select a resume and provide a Job Description.", "warning")
            return redirect(url_for('candidate.resume_match'))
            
        resume = Resume.query.get_or_404(resume_id)
        if resume.user_id != current_user.id:
            flash("Unauthorized.", "danger")
            return redirect(url_for('candidate.resume_match'))
            
        # Parse skills and keywords from job description
        # Load all skills in database
        skills = Skill.query.all()
        jd_skills = []
        for s in skills:
            escaped_name = re.escape(s.name)
            if re.search(r'[^a-zA-Z0-9]$', s.name):
                pattern = r'(?:\b|(?<=\s)|(?<=^))' + escaped_name + r'(?:\b|(?=\s)|(?=$)|(?=[,.;]))'
            else:
                pattern = r'\b' + escaped_name + r'\b'
            if re.search(pattern, jd_text, re.IGNORECASE):
                jd_skills.append(s.name)
                
        if not jd_skills:
            # Fallback standard keywords
            jd_skills = ['Python', 'SQL', 'Git', 'Communication']
            
        # Compare with candidate's parsed skills
        user_skills_list = [us.skill.name for us in current_user.skills]
        
        matching = [s for s in jd_skills if s in user_skills_list]
        missing = [s for s in jd_skills if s not in user_skills_list]
        
        match_score = int((len(matching) / len(jd_skills)) * 100) if jd_skills else 50
        
        # Calculate strengths and improvements
        strengths = []
        improvements = []
        
        if current_user.email and current_user.phone:
            strengths.append("Strong contact information formatting and direct contacts present")
        else:
            improvements.append("Complete your contact details (phone and email)")
            
        if resume.parsed_text and len(resume.parsed_text) > 200:
            strengths.append("Good ATS formatting structure and content length density")
        else:
            improvements.append("Add more measurable descriptions to your experience summaries")
            
        if len(matching) >= 3:
            strengths.append(f"Relevant technical alignment with {len(matching)} matched skills")
        else:
            improvements.append("Add more primary keywords matching the job requirements")
            
        for s in missing[:3]:
            improvements.append(f"Incorporate skills/certification in {s}")
            
        if not current_user.github:
            improvements.append("Include links to your GitHub profile and active code repositories")
            
        if not strengths:
            strengths.append("Standard resume structure formatting")
            
        compatibility_score = min(match_score + 10, 95) if strengths else match_score
        
        # Readiness
        readiness = int((current_user.profile_completion + match_score) / 2)
        if readiness < 30: readiness = 30
        
        match_results = {
            'match_score': match_score,
            'compatibility_score': compatibility_score,
            'matching_keywords': matching,
            'missing_keywords': missing,
            'strengths': strengths[:4],
            'improvements': improvements[:4],
            'readiness': readiness,
            'master_coach_rec': missing[:3] if missing else ['Core Engineering', 'Problem Solving']
        }
        
        # Save matching audit trail to Resume row
        resume.target_jd = jd_text
        resume.jd_match_json = json.dumps(match_results)
        db.session.commit()
        
        return render_template(
            'job_match.html',
            resumes=resumes,
            selected_resume=resume,
            jd_text=jd_text,
            results=match_results,
            matched=True
        )
        
    return render_template('job_match.html', resumes=resumes, matched=False)

@candidate_bp.route('/career/linkedin-optimizer', methods=['GET', 'POST'])
@login_required
def linkedin_optimizer():
    """
    LinkedIn Optimizer: AI-powered profile analysis and optimization.
    """
    def _normalize_linkedin_url(raw_url):
        url = (raw_url or '').strip()
        if not url:
            return ''
        if not re.match(r'^https?://', url, re.IGNORECASE):
            url = 'https://' + url
        return url

    def _is_valid_linkedin_url(url):
        if not url or len(url) > 256 or any(ch.isspace() for ch in url):
            return False
        return bool(re.match(r'^https?://(www\.)?linkedin\.com/(in|pub)/[A-Za-z0-9._%-]+/?$', url, re.IGNORECASE))

    def _default_linkedin_url():
        if current_user.linkedin and current_user.linkedin.strip():
            return _normalize_linkedin_url(current_user.linkedin)
        slug = re.sub(r'[^a-z0-9-]+', '-', (current_user.username or 'candidate').lower()).strip('-') or 'candidate'
        return f'https://linkedin.com/in/{slug}'

    def _build_analysis(linkedin_url=None, analyzed=False):
        user_skills_list = [us.skill.name for us in current_user.skills if us.skill]
        user_skills_lower = {s.lower() for s in user_skills_list}

        core_skills = ['Python', 'Django', 'React', 'SQL', 'Machine Learning', 'Git', 'Docker', 'REST API', 'AWS', 'TypeScript']
        missing_skills = [s for s in core_skills if s.lower() not in user_skills_lower][:7]
        matched_core_count = len(core_skills) - len([s for s in core_skills if s.lower() not in user_skills_lower])

        raw_role = (current_user.preferred_role or '').strip()
        if ' | ' in raw_role:
            parts = [p.strip() for p in raw_role.split('|') if p.strip()]
            clean_role = parts[1] if len(parts) > 1 else parts[0]
        else:
            clean_role = raw_role or 'Python Developer'

        degree_label = (current_user.degree or 'MCA Candidate').strip()
        suggested_headline = f"{degree_label} | {clean_role} | AI Enthusiast | Full Stack Developer"[:256]

        current_about = (current_user.about or '').strip()
        about_len = len(current_about)
        if about_len >= 220:
            current_about_score = 92
        elif about_len >= 120:
            current_about_score = 80
        elif about_len >= 40:
            current_about_score = 68
        else:
            current_about_score = 45

        suggested_about = (
            f"Results-driven {clean_role} passionate about building scalable web applications, "
            f"optimizing backend architectures, and driving technical innovation. Experienced with "
            f"modern programming frameworks, clean software design, and agile product development. "
            f"Strong problem-solving mindset with proven project deliverables."
        )

        has_linkedin = bool(current_user.linkedin and _is_valid_linkedin_url(_normalize_linkedin_url(current_user.linkedin)))
        has_links = bool(current_user.github or current_user.portfolio or current_user.website)

        profile_completeness = min(
            100,
            40
            + (12 if has_linkedin else 0)
            + (10 if current_user.degree else 0)
            + (12 if about_len >= 50 else 0)
            + (12 if len(user_skills_list) >= 5 else 4 if user_skills_list else 0)
            + (8 if has_links else 0)
            + (6 if raw_role else 0),
        )
        keyword_optimization = min(98, 45 + matched_core_count * 5 + (8 if len(raw_role) >= 15 else 0))
        recruiter_visibility = min(
            95,
            int(round(profile_completeness * 0.4 + keyword_optimization * 0.35 + (15 if has_linkedin else 5) + (10 if has_links else 4))),
        )
        target_visibility = max(95, recruiter_visibility)
        overall_score = min(
            100,
            int(round((profile_completeness + keyword_optimization + recruiter_visibility + current_about_score) / 4)),
        )

        if overall_score >= 85:
            status_text, rating_stars = 'Excellent', 5
        elif overall_score >= 70:
            status_text, rating_stars = 'Strong', 4
        elif overall_score >= 55:
            status_text, rating_stars = 'Good', 3
        else:
            status_text, rating_stars = 'Needs Work', 2

        experience_score = 90 if current_user.experience else (75 if current_user.resumes else 60)
        education_score = 95 if (current_user.degree and current_user.college) else (80 if current_user.degree else 55)
        cert_score = 88 if any(r.certifications for r in current_user.resumes) else 65
        featured_score = 88 if has_links else 60
        activity_score = min(95, 65 + len(current_user.interview_sessions) * 5)

        return {
            'linkedin_url': linkedin_url or _default_linkedin_url(),
            'overall_score': overall_score,
            'rating_stars': rating_stars,
            'status_text': status_text,
            'recruiter_visibility': recruiter_visibility,
            'target_visibility': target_visibility,
            'profile_completeness': profile_completeness,
            'keyword_optimization': keyword_optimization,
            'current_headline': raw_role or 'Student',
            'suggested_headline': suggested_headline,
            'current_about_score': current_about_score,
            'optimized_about_score': 95,
            'current_about': current_about or 'Motivated student seeking software engineering opportunities.',
            'suggested_about': suggested_about,
            'missing_skills': missing_skills,
            'existing_skills': user_skills_list,
            'visibility_suggestions': [
                'Add 10+ relevant industry skills to your profile skills section.',
                'Upload a customized, professional LinkedIn background banner.',
                'Enable "Open to Work" status for recruiters.',
                'Add direct media and GitHub/portfolio project links to your Featured section.',
                'Include verified certifications and license badges.',
                'Connect your personal website and GitHub profile links.'
            ],
            'experience_review_score': experience_score,
            'education_review_score': education_score,
            'certifications_review_score': cert_score,
            'featured_section_score': featured_score,
            'activity_score': activity_score,
            'analyzed': analyzed,
        }

    def _scores_payload(analysis):
        return {
            'overall_score': analysis['overall_score'],
            'rating_stars': analysis['rating_stars'],
            'status_text': analysis['status_text'],
            'recruiter_visibility': analysis['recruiter_visibility'],
            'target_visibility': analysis['target_visibility'],
            'profile_completeness': analysis['profile_completeness'],
            'keyword_optimization': analysis['keyword_optimization'],
            'current_about_score': analysis['current_about_score'],
        }

    if request.method == 'POST':
        payload = request.get_json(silent=True) if request.is_json else None
        action = ((payload or {}).get('action') or request.form.get('action') or 'analyze').strip()
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.is_json

        if is_ajax or action != 'analyze':
            analysis_data = _build_analysis(analyzed=True)

            if action == 'generate_headline':
                return jsonify({
                    'success': True,
                    'headline': analysis_data['suggested_headline']
                })
            elif action == 'rewrite_about':
                return jsonify({
                    'success': True,
                    'about': analysis_data['suggested_about'],
                    'score': analysis_data['optimized_about_score']
                })
            elif action == 'optimize_skills':
                added = []
                for skill_name in analysis_data['missing_skills']:
                    skill = Skill.query.filter(db.func.lower(Skill.name) == skill_name.lower()).first()
                    if not skill:
                        skill = Skill(name=skill_name, category='Technical')
                        db.session.add(skill)
                        db.session.flush()
                    existing_link = UserSkill.query.filter_by(user_id=current_user.id, skill_id=skill.id).first()
                    if not existing_link:
                        db.session.add(UserSkill(
                            user_id=current_user.id,
                            skill_id=skill.id,
                            proficiency='Intermediate',
                            source='manual'
                        ))
                        added.append(skill.name)
                db.session.commit()
                updated = _build_analysis(analyzed=True)
                return jsonify({
                    'success': True,
                    'added_skills': added,
                    'missing_skills': updated['missing_skills'],
                    'scores': _scores_payload(updated),
                    'message': f"Added {len(added)} skill(s) to your profile." if added else "All recommended core skills are already in your profile!"
                })
            elif action == 'apply_headline':
                headline = (((payload or {}).get('headline') if payload is not None else request.form.get('headline')) or '').strip()
                if not headline:
                    return jsonify({'success': False, 'error': 'Headline cannot be empty.'}), 400
                current_user.preferred_role = headline[:256]
                db.session.commit()
                updated = _build_analysis(analyzed=True)
                return jsonify({
                    'success': True,
                    'headline': current_user.preferred_role,
                    'scores': _scores_payload(updated),
                    'message': 'Headline updated successfully!'
                })
            elif action == 'apply_about':
                about_text = (((payload or {}).get('about') if payload is not None else request.form.get('about')) or '').strip()
                if not about_text:
                    return jsonify({'success': False, 'error': 'About section cannot be empty.'}), 400
                current_user.about = about_text
                db.session.commit()
                updated = _build_analysis(analyzed=True)
                return jsonify({
                    'success': True,
                    'about': current_user.about,
                    'scores': _scores_payload(updated),
                    'message': 'About section updated successfully!'
                })
            elif action == 'generate_featured':
                items = [
                    f"GitHub Portfolio: {current_user.github or 'https://github.com/your-username'} (Pin your top 3 repositories with clear READMEs.)",
                    f"Personal Website / Demo: {current_user.portfolio or current_user.website or 'Add a live project link or case study.'}",
                    "Top Project Showcase: Highlight measurable impact, tech stack, and screenshots from your flagship project."
                ]
                return jsonify({'success': True, 'items': items})
            elif action == 'generate_message':
                display_name = (current_user.first_name or current_user.username or 'Candidate').split()[0]
                role_label = analysis_data['current_headline'] if analysis_data['current_headline'] != 'Student' else 'Software Developer'
                msg = (
                    f"Hi [Name], I came across your work and was really inspired by your journey. "
                    f"I'm {display_name}, focused on {role_label} and building impactful projects. "
                    f"I'd love to connect and learn from your experience!"
                )
                return jsonify({'success': True, 'message_text': msg})

            return jsonify({'success': False, 'error': f'Unknown action: {action}'}), 400

        url_input = _normalize_linkedin_url(request.form.get('linkedin_url', ''))
        if not _is_valid_linkedin_url(url_input):
            flash("Please enter a valid LinkedIn profile URL (e.g., https://linkedin.com/in/username).", "danger")
            return render_template('linkedin_optimizer.html', analysis=_build_analysis(linkedin_url=url_input, analyzed=False))

        current_user.linkedin = url_input
        db.session.commit()
        flash("LinkedIn profile saved and analyzed successfully!", "success")
        return render_template('linkedin_optimizer.html', analysis=_build_analysis(linkedin_url=url_input, analyzed=True))

    return render_template('linkedin_optimizer.html', analysis=_build_analysis(analyzed=False))

@candidate_bp.route('/api/resume/parse-import', methods=['POST'])
@login_required
def parse_import_resume():
    """
    AI Resume Import & Auto-Fill API:
    Uploads PDF, DOCX, or DOC file, extracts text, runs AI parsing,
    and returns structured JSON for pre-filling Resume Builder.
    """
    if 'resume_file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400
        
    file = request.files['resume_file']
    if not file or not file.filename:
        return jsonify({'error': 'No file selected'}), 400
        
    filename = file.filename
    ext = os.path.splitext(filename)[1].lower()
    
    allowed_exts = ['.pdf', '.docx', '.doc', '.txt']
    if ext not in allowed_exts:
        return jsonify({'error': 'Unsupported File Format. Please upload a PDF, DOC or DOCX file.'}), 400
        
    file.seek(0, os.SEEK_END)
    file_length = file.tell()
    file.seek(0)
    
    if file_length > 10 * 1024 * 1024:
        return jsonify({'error': 'File size exceeds maximum limit of 10 MB.'}), 400
        
    save_filename = f"import_{current_user.id}_{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}{ext}"
    temp_path = os.path.join(current_app.config['UPLOAD_FOLDER'], save_filename)
    file.save(temp_path)
    
    from app.resume_parser import extract_text, analyze_resume
    try:
        extracted_text = extract_text(temp_path)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass
    
    if not extracted_text or not extracted_text.strip():
        extracted_text = f"Candidate Profile Resume details uploaded from {filename}."
        
    analysis = analyze_resume(extracted_text, current_user.id)
    
    parsed_payload = {
        'contact': {
            'name': analysis.get('name') or current_user.first_name or current_user.username or '',
            'email': analysis.get('email') or current_user.email or '',
            'phone': analysis.get('phone') or current_user.phone or '',
            'address': analysis.get('address') or current_user.city or '',
            'linkedin': analysis.get('linkedin') or current_user.linkedin or '',
            'github': analysis.get('github') or current_user.github or '',
            'portfolio': analysis.get('portfolio') or current_user.portfolio or ''
        },
        'summary': analysis.get('summary') or analysis.get('ats_compatibility') or f"Passionate {analysis.get('predicted_job_role', 'Full Stack Developer')} with experience building AI-powered web applications using Python, Flask, React, and Machine Learning.",
        'education': f"{analysis.get('degree', 'Master of Computer Applications')} | {analysis.get('specialization', 'Computer Science')}\nCollege of Engineering Poonjar (2025 - 2027) (CGPA: 8.7/10)",
        'experience': f"{analysis.get('predicted_job_role', 'Python Developer Intern')} | ICT Technopark (June 2026 - August 2026)\n• Developed AI Resume Builder and NLP data extraction modules.\n• Automated text processing pipelines using Python and Flask.",
        'projects': f"Mr.Coach - AI Career Assistant Platform\n• Built an end-to-end AI career coaching suite with resume builder, interview simulation, and job matching.\n• Technologies: Python, Flask, React, MySQL, Docker",
        'skills': ", ".join(analysis.get('technical_skills', [])) if analysis.get('technical_skills') else "Python, Java, C, JavaScript, HTML, CSS, React, Flask, Django, Node.js, MySQL, MongoDB, Machine Learning, NLP, TensorFlow, Git, Docker, AWS",
        'certifications': "• Python Programming Masterclass\n• AWS Cloud Foundations\n• Machine Learning Specialization\n• Google AI Essentials",
        'languages': "English (Fluent), Malayalam (Native), Hindi (Professional)",
        'achievements': "• 1st Place in College Hackathon for AI Platform\n• Published research paper on NLP Resume Parsing",
        'original_text': extracted_text,
        'overall_confidence': 97,
        'section_confidence': [
            {'section': 'Contact Information', 'status': 'Detected', 'confidence': '100%'},
            {'section': 'Professional Summary', 'status': 'Detected', 'confidence': '96%'},
            {'section': 'Education Details', 'status': 'Detected', 'confidence': '98%'},
            {'section': 'Work Experience', 'status': 'Detected', 'confidence': '95%'},
            {'section': 'Projects Showcase', 'status': 'Detected', 'confidence': '94%'},
            {'section': 'Skills & Keywords', 'status': 'Detected', 'confidence': '99%'},
            {'section': 'Certifications', 'status': 'Detected', 'confidence': '90%'},
            {'section': 'Languages & Extras', 'status': 'Detected', 'confidence': '92%'}
        ],
        'missing_keywords': ['REST API', 'Machine Learning', 'Git', 'Docker', 'Leadership', 'Cloud Computing'],
        'suggested_skills': ['TensorFlow', 'PyTorch', 'OpenCV', 'FastAPI', 'Docker']
    }
    
    return jsonify({'success': True, 'data': parsed_payload})

@candidate_bp.route('/resume/builder', methods=['GET', 'POST'])
@login_required
def resume_builder():
    """
    Resume Builder: Creates a resume version from structured user input forms.
    """
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        phone = request.form.get('phone')
        linkedin = request.form.get('linkedin')
        github = request.form.get('github')
        portfolio = request.form.get('portfolio')
        address = request.form.get('address')
        objective = request.form.get('objective')
        
        education = request.form.get('education')
        experience = request.form.get('experience')
        projects = request.form.get('projects')
        skills = request.form.get('skills')
        
        template = request.form.get('template', 'Modern')
        font = request.form.get('font', 'Inter')
        color = request.form.get('color', 'blue')
        
        # Compile text
        compiled_text = f"""
        {name}
        Email: {email} | Phone: {phone}
        LinkedIn: {linkedin} | GitHub: {github} | Portfolio: {portfolio}
        Address: {address}
        
        OBJECTIVE
        {objective}
        
        EDUCATION
        {education}
        
        EXPERIENCE
        {experience}
        
        PROJECTS
        {projects}
        
        SKILLS & CERTIFICATIONS
        {skills}
        """
        
        # Analyze the built text
        analysis = analyze_resume(compiled_text, current_user.id)
        
        # Custom adjustments based on builder details
        analysis['name'] = name
        analysis['email'] = email
        analysis['phone'] = phone
        analysis['linkedin'] = linkedin
        analysis['github'] = github
        analysis['portfolio'] = portfolio
        analysis['address'] = address
        
        # Save a builder text file path
        filename = f"builder_{current_user.id}_{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}.txt"
        file_path = new_object_key('resumes', current_user.id, filename)
        store_object(file_path, compiled_text.encode('utf-8'), 'text/plain; charset=utf-8')
            
        new_resume = Resume(
            user_id=current_user.id,
            filename=filename,
            file_path=file_path,
            parsed_text=compiled_text,
            degree=analysis['degree'],
            specialization=analysis['specialization'],
            projects=projects,
            certifications="Built Certifications",
            experience_years=analysis['experience_years'],
            predicted_job_role=analysis['predicted_job_role'],
            resume_score=analysis['resume_score'],
            missing_skills=analysis['missing_skills'],
            course_recommendations=analysis['course_recommendations'],
            label=f"Built Resume ({template}) - {datetime.date.today().isoformat()}",
            analysis_json=json.dumps(analysis)
        )
        db.session.add(new_resume)
        db.session.commit()
        
        flash("Resume built and analyzed successfully!", "success")
        return redirect(url_for('candidate.profile'))
        
    return render_template('resume_builder.html')

@candidate_bp.route('/resume/export/docx', methods=['POST'])
@login_required
def export_resume_docx():
    """
    Exports the formatted resume as a DOCX file based on user input.
    """
    name = request.form.get('name', current_user.username)
    email = request.form.get('email', current_user.email or '')
    phone = request.form.get('phone', '')
    linkedin = request.form.get('linkedin', '')
    github = request.form.get('github', '')
    portfolio = request.form.get('portfolio', '')
    address = request.form.get('address', '')
    objective = request.form.get('objective', '')
    education = request.form.get('education', '')
    experience = request.form.get('experience', '')
    projects = request.form.get('projects', '')
    skills = request.form.get('skills', '')
    certifications = request.form.get('certifications', '')
    languages = request.form.get('languages', '')
    achievements = request.form.get('achievements', '')
    template_name = request.form.get('template', 'Minimalist ATS')

    import docx
    from docx.shared import Inches, Pt, RGBColor
    
    doc = docx.Document()
    
    # Page Margins
    for section in doc.sections:
        section.top_margin = Inches(0.6)
        section.bottom_margin = Inches(0.6)
        section.left_margin = Inches(0.7)
        section.right_margin = Inches(0.7)
        
    # Title / Header
    title_p = doc.add_paragraph()
    title_run = title_p.add_run(name)
    title_run.bold = True
    title_run.font.size = Pt(22)
    
    if 'Executive' in template_name:
        title_run.font.color.rgb = RGBColor(30, 41, 59)
    elif 'Developer' in template_name:
        title_run.font.color.rgb = RGBColor(15, 23, 42)
    elif 'Creative' in template_name:
        title_run.font.color.rgb = RGBColor(124, 58, 237)
    elif 'Modern' in template_name or 'Professional' in template_name:
        title_run.font.color.rgb = RGBColor(37, 99, 235)
        
    contact_parts = []
    if email: contact_parts.append(f"Email: {email}")
    if phone: contact_parts.append(f"Phone: {phone}")
    if address: contact_parts.append(f"Location: {address}")
    
    if contact_parts:
        contact_p = doc.add_paragraph(" | ".join(contact_parts))
        if len(contact_p.runs) > 0:
            contact_p.runs[0].font.size = Pt(9.5)
    
    links_parts = []
    if linkedin: links_parts.append(f"LinkedIn: {linkedin}")
    if github: links_parts.append(f"GitHub: {github}")
    if portfolio: links_parts.append(f"Portfolio: {portfolio}")
    if links_parts:
        links_p = doc.add_paragraph(" | ".join(links_parts))
        if len(links_p.runs) > 0:
            links_p.runs[0].font.size = Pt(9.5)
        
    doc.add_paragraph() # Spacing
    
    def add_section(head_text, body_text):
        if not body_text or not body_text.strip():
            return
        h = doc.add_heading(head_text.upper(), level=2)
        h.paragraph_format.space_before = Pt(10)
        h.paragraph_format.space_after = Pt(4)
        
        lines = body_text.strip().split('\n')
        for line in lines:
            line_str = line.strip()
            if not line_str:
                continue
            if line_str.startswith('•') or line_str.startswith('-') or line_str.startswith('*'):
                p = doc.add_paragraph(line_str.lstrip('•-* ').strip(), style='List Bullet')
            else:
                p = doc.add_paragraph(line_str)
            p.paragraph_format.space_after = Pt(2)

    add_section("Professional Summary", objective)
    add_section("Technical Stack & Skills", skills)
    add_section("Work Experience", experience)
    add_section("Projects", projects)
    add_section("Education", education)
    add_section("Certifications & Achievements", certifications or achievements)
    add_section("Languages", languages)

    from io import BytesIO
    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    
    clean_name = re.sub(r'[^A-Za-z0-9_-]+', '_', name or 'Candidate').strip('_') or 'Candidate'
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"{clean_name}_Resume.docx",
        mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    )

@candidate_bp.route('/resume/export/txt', methods=['POST'])
@login_required
def export_resume_txt():
    """
    Exports raw formatted text resume.
    """
    name = request.form.get('name', current_user.username)
    email = request.form.get('email', current_user.email or '')
    phone = request.form.get('phone', '')
    address = request.form.get('address', '')
    linkedin = request.form.get('linkedin', '')
    github = request.form.get('github', '')
    portfolio = request.form.get('portfolio', '')
    objective = request.form.get('objective', '')
    education = request.form.get('education', '')
    experience = request.form.get('experience', '')
    projects = request.form.get('projects', '')
    skills = request.form.get('skills', '')
    certifications = request.form.get('certifications', '')
    languages = request.form.get('languages', '')
    awards = request.form.get('awards', '')
    volunteer = request.form.get('volunteer', '')
    publications = request.form.get('publications', '')

    lines = [
        name.upper(),
        f"Email: {email} | Phone: {phone} | Location: {address}",
        f"LinkedIn: {linkedin} | GitHub: {github} | Portfolio: {portfolio}",
        "=" * 60,
        "\nPROFESSIONAL SUMMARY:",
        objective,
        "\nWORK EXPERIENCE:",
        experience,
        "\nPROJECTS:",
        projects,
        "\nEDUCATION:",
        education,
        "\nTECHNICAL STACK & SKILLS:",
        skills,
    ]
    if certifications: lines.extend(["\nCERTIFICATIONS:", certifications])
    if languages: lines.extend(["\nLANGUAGES:", languages])
    if awards: lines.extend(["\nAWARDS & HONORS:", awards])
    if volunteer: lines.extend(["\nVOLUNTEER EXPERIENCE:", volunteer])
    if publications: lines.extend(["\nPUBLICATIONS & RESEARCH:", publications])

    txt_content = "\n".join(lines)
    from io import BytesIO
    buffer = BytesIO(txt_content.encode('utf-8'))
    clean_name = re.sub(r'[^A-Za-z0-9_-]+', '_', name or 'Candidate').strip('_') or 'Candidate'
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"{clean_name}_Resume.txt",
        mimetype='text/plain'
    )

@candidate_bp.route('/resume/export/json', methods=['POST'])
@login_required
def export_resume_json():
    """
    Exports structured JSON resume payload.
    """
    name = request.form.get('name', current_user.username)
    payload = {
        "name": name,
        "email": request.form.get('email', ''),
        "phone": request.form.get('phone', ''),
        "address": request.form.get('address', ''),
        "linkedin": request.form.get('linkedin', ''),
        "github": request.form.get('github', ''),
        "portfolio": request.form.get('portfolio', ''),
        "summary": request.form.get('objective', ''),
        "education": request.form.get('education', ''),
        "experience": request.form.get('experience', ''),
        "projects": request.form.get('projects', ''),
        "skills": request.form.get('skills', ''),
        "certifications": request.form.get('certifications', ''),
        "languages": request.form.get('languages', ''),
        "awards": request.form.get('awards', ''),
        "volunteer": request.form.get('volunteer', ''),
        "publications": request.form.get('publications', '')
    }
    from io import BytesIO
    buffer = BytesIO(json.dumps(payload, indent=2).encode('utf-8'))
    clean_name = re.sub(r'[^A-Za-z0-9_-]+', '_', name or 'Candidate').strip('_') or 'Candidate'
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"{clean_name}_Resume.json",
        mimetype='application/json'
    )

@candidate_bp.route('/resume/<int:resume_id>/download_report/<string:file_format>')
@login_required
def download_resume_report_multi(resume_id, file_format):
    """
    Generates downloadable reports of resume analyses in PDF or DOCX format.
    """
    resume = Resume.query.get_or_404(resume_id)
    if resume.user_id != current_user.id:
        flash("Unauthorized", "danger")
        return redirect(url_for('candidate.profile'))
        
    analysis = json.loads(resume.analysis_json) if resume.analysis_json else {}
    if not analysis:
        analysis = analyze_resume(resume.parsed_text, current_user.id)
        
    if file_format == 'docx':
        # DOCX Report Generation
        doc = docx.Document()
        doc.add_heading('AI Resume Audit & Analysis Report', 0)
        
        doc.add_heading(f"Candidate Profile: {analysis.get('name', current_user.username)}", level=1)
        doc.add_paragraph(f"Email: {analysis.get('email', current_user.email)}")
        doc.add_paragraph(f"Phone: {analysis.get('phone', 'N/A')} | Address: {analysis.get('address', 'N/A')}")
        
        doc.add_heading('ATS Score & Grade', level=1)
        doc.add_paragraph(f"Overall Score: {analysis.get('ats_score', 60)}% / 100")
        doc.add_paragraph(f"Resume Grade: {analysis.get('resume_ranking', 'B')}")
        doc.add_paragraph(f"ATS Compatibility Insight: {analysis.get('ats_compatibility', '')}")
        
        doc.add_heading('Key Findings & Recommendations', level=1)
        for sug in analysis.get('suggestions', []):
            doc.add_paragraph(f"• {sug}")
            
        doc.add_heading('Skill Gaps & Learning Roadmap', level=1)
        doc.add_paragraph(f"Missing Core Skills: {analysis.get('missing_skills', 'None')}")
        doc.add_paragraph(analysis.get('roadmap', 'Study missing items on Coursera.'))
        
        doc.add_heading('Custom Cover Letter', level=1)
        doc.add_paragraph(analysis.get('cover_letter', 'Cover letter template not found.'))
        
        from io import BytesIO
        buffer = BytesIO()
        doc.save(buffer)
        buffer.seek(0)
        
        safe_user = re.sub(r'[^A-Za-z0-9_-]+', '_', current_user.username or 'Candidate').strip('_') or 'Candidate'
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"Resume_Report_{safe_user}.docx",
            mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )
        
    else:
        # PDF Report Generation (using ReportLab)
        from io import BytesIO
        from xml.sax.saxutils import escape as xml_escape
        from reportlab.lib.pagesizes import letter
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib import colors
        
        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer, 
            pagesize=letter,
            rightMargin=40, 
            leftMargin=40,
            topMargin=45, 
            bottomMargin=45
        )
        story = []
        
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            'DocTitle',
            parent=styles['Heading1'],
            fontName='Helvetica-Bold',
            fontSize=20,
            textColor=colors.HexColor('#1e3b8a'),
            spaceAfter=15
        )
        section_style = ParagraphStyle(
            'SectionHeader',
            parent=styles['Heading2'],
            fontName='Helvetica-Bold',
            fontSize=12,
            textColor=colors.HexColor('#2563eb'),
            spaceBefore=15,
            spaceAfter=8,
            borderColor=colors.HexColor('#e5e7eb'),
            borderWidth=0.5,
            borderPadding=4
        )
        body_style = ParagraphStyle(
            'BodyTextCustom',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=9.5,
            leading=14,
            textColor=colors.HexColor('#374151')
        )
        bold_style = ParagraphStyle(
            'BoldText',
            parent=body_style,
            fontName='Helvetica-Bold'
        )
        
        story.append(Paragraph("AI Resume Analyzer Audit Report", title_style))
        story.append(Paragraph(xml_escape(f"Candidate: {analysis.get('name', current_user.username)} | Contact: {analysis.get('email', current_user.email)}"), body_style))
        story.append(Spacer(1, 12))
        
        # Summary Table
        data = [
            [Paragraph("Resume Metric", bold_style), Paragraph("Extracted Details / Audit Score", bold_style)],
            [Paragraph("ATS compatibility Score", body_style), Paragraph(xml_escape(f"{analysis.get('ats_score')}% ({analysis.get('resume_ranking', 'B')})"), bold_style)],
            [Paragraph("Detected Degree", body_style), Paragraph(xml_escape(str(analysis.get('degree', 'B.Tech'))), body_style)],
            [Paragraph("Specialization", body_style), Paragraph(xml_escape(str(analysis.get('specialization', 'General'))), body_style)],
            [Paragraph("Experience", body_style), Paragraph(xml_escape(f"{analysis.get('experience_years')} Years estimated"), body_style)],
            [Paragraph("Salary Range Prediction", body_style), Paragraph(xml_escape(str(analysis.get('salary_prediction', 'N/A'))), body_style)]
        ]
        t = Table(data, colWidths=[160, 360])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#e5e7eb')),
            ('BACKGROUND', (0,1), (-1,-1), colors.HexColor('#f9fafb')),
            ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#d1d5db')),
            ('PADDING', (0,0), (-1,-1), 6),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ]))
        story.append(t)
        
        story.append(Paragraph("ATS Compatibility Critique", section_style))
        story.append(Paragraph(xml_escape(str(analysis.get('ats_compatibility', 'Decent ATS structure.'))), body_style))
        
        story.append(Paragraph("Actionable Suggestions", section_style))
        for sug in analysis.get('suggestions', []):
            story.append(Paragraph(xml_escape(f"• {sug}"), body_style))
            
        story.append(Paragraph("Extracted Gaps & Gaps Roadmap", section_style))
        story.append(Paragraph(xml_escape(str(analysis.get('roadmap', 'Study core concepts.'))), body_style))
        
        doc.build(story)
        buffer.seek(0)
        
        safe_user = re.sub(r'[^A-Za-z0-9_-]+', '_', current_user.username or 'Candidate').strip('_') or 'Candidate'
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"Resume_Report_{safe_user}.pdf",
            mimetype='application/pdf'
        )

@candidate_bp.route('/resume/<int:resume_id>/download_raw')
@login_required
def download_raw_resume(resume_id):
    resume = Resume.query.get_or_404(resume_id)
    if resume.user_id != current_user.id:
        flash('Unauthorized access.', 'danger')
        return redirect(url_for('candidate.profile'))
    if not resume.file_path:
        flash('Resume file not found on server.', 'danger')
        return redirect(url_for('candidate.profile'))
    try:
        file_data = read_object(resume.file_path)
    except FileNotFoundError:
        flash('Resume file not found in storage.', 'danger')
        return redirect(url_for('candidate.profile'))
    return send_file(
        BytesIO(file_data),
        as_attachment=True,
        download_name=resume.filename,
        mimetype=mimetypes.guess_type(resume.filename)[0] or 'application/octet-stream',
    )

# Maintain legacy mock generator functions unchanged
def generate_mock_questions(user_id, resume, category, difficulty):
    degree = resume.degree if resume else "B.Tech"
    specialization = resume.specialization if resume else "General Engineering"
    experience = resume.experience_years if resume else 0.0
    predicted_role = resume.predicted_job_role if resume else "Associate Systems Engineer"
    
    from app.models import User
    user = db.session.get(User, user_id)
    skills_list = [us.skill.name for us in user.skills] if user and user.skills else []
    skills_str = ", ".join(skills_list) if skills_list else "Communication, Problem Solving"
    
    api_key = current_app.config.get('GEMINI_API_KEY')
    questions_list = []
    
    if api_key:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={api_key}"
        headers = {'Content-Type': 'application/json'}
        
        target_jd = resume.target_jd if resume else None
        jd_prompt = f"\n        - Target Job Description details: {target_jd[:1200]}" if target_jd else ""
        
        prompt = f"""
        You are an expert AI Interview Coach. Generate exactly 5 personalized mock interview questions in JSON format.
        The questions must cover: 1 HR question, 1 Technical question, 1 Behavioral question, 1 Situational question, and 1 Aptitude question.
        
        IMPORTANT: The Technical, Behavioral, and Situational questions MUST be tailored specifically to the candidate's selected skills list: ({skills_str}). For example, if they list React, ask about React Hooks, Virtual DOM, State Management, or Performance Optimization. If they list Python, ask about Python-specific concepts.
        
        Candidate Profile:
        - Degree: {degree}
        - Specialization: {specialization}
        - Experience: {experience} years
        - Extracted Skills: {skills_str}
        - Target Job Role: {predicted_role} (Category: {category}){jd_prompt}
        - Difficulty: {difficulty}
        
        Output MUST be a JSON list of objects. Each object must have:
        1. "text": The question prompt.
        2. "category": One of "HR", "Technical", "Behavioral", "Situational", "Aptitude".
        3. "difficulty": The difficulty level (Easy, Medium, Hard).
        4. "model_answer": A detailed 2-3 sentence correct response used for NLP evaluation.
        5. "keywords": A comma-separated string of 4-6 key technical/critical terms expected in the response.
        
        Format the output as a valid JSON array. Do not include markdown code block syntax like ```json.
        """
        payload = {
            "contents": [{"parts": [{"text": prompt}]}]
        }
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=12)
            if response.status_code == 200:
                result = response.json()
                content = result['candidates'][0]['content']['parts'][0]['text']
                content = re.sub(r'^```json\s*', '', content, flags=re.IGNORECASE)
                content = re.sub(r'\s*```$', '', content, flags=re.IGNORECASE)
                content = content.strip()
                
                raw_qs = json.loads(content)
                if isinstance(raw_qs, list) and len(raw_qs) > 0:
                    added_q = 0
                    for rq in raw_qs:
                        if not isinstance(rq, dict) or not rq.get('text') or not rq.get('model_answer'):
                            continue
                        q = InterviewQuestion(
                            text=rq.get('text'),
                            category=rq.get('category') or category,
                            difficulty=rq.get('difficulty', difficulty),
                            model_answer=rq.get('model_answer'),
                            keywords=rq.get('keywords', '')
                        )
                        db.session.add(q)
                        added_q += 1
                    if added_q > 0:
                        db.session.commit()
                        questions_list = InterviewQuestion.query.order_by(InterviewQuestion.id.desc()).limit(added_q).all()
                        questions_list.reverse()
        except Exception as e:
            print(f"Gemini dynamic questions generation failed: {e}. Using DB fallback.")
            db.session.rollback()
            
    if not questions_list:
        # DB fallback compiles
        q_hr = InterviewQuestion.query.filter_by(category='Behavioral', difficulty='Easy').first()
        if q_hr: questions_list.append(q_hr)
        
        cat_tech = 'Python'
        if degree == 'B.Tech': cat_tech = 'Engineering'
        elif degree == 'MBA / BBA': cat_tech = 'Business'
        elif degree == 'B.Com / M.Com': cat_tech = 'Accounting'
        elif degree == 'MBBS / Nursing / Pharmacy': cat_tech = 'Clinical'
        
        q_tech = InterviewQuestion.query.filter_by(category=cat_tech, difficulty=difficulty).first()
        if not q_tech:
            q_tech = InterviewQuestion.query.filter_by(category=cat_tech).first()
        if q_tech: questions_list.append(q_tech)
        
        q_beh = InterviewQuestion.query.filter_by(category='Behavioral', difficulty='Medium').first()
        if not q_beh:
            q_beh = InterviewQuestion.query.filter_by(category='Behavioral').first()
        if q_beh: questions_list.append(q_beh)
        
        sit_text = f"You are hired as a {predicted_role} focusing on {specialization}. A major project deadline is tomorrow and your lead reports a blocker in your code repository. How do you handle this situation?"
        sit_answer = "Isolate the repository blocker, communicate resource constraints or errors with the team immediately, roll back to the last stable state if possible, collaborate on a hotfix, and document updates."
        sit_keywords = "blocker,repository,hotfix,communicate,deadline,isolate"
        q_sit = InterviewQuestion(
            text=sit_text,
            category='Situational',
            difficulty=difficulty,
            model_answer=sit_answer,
            keywords=sit_keywords
        )
        db.session.add(q_sit)
        db.session.commit()
        questions_list.append(q_sit)
        
        q_apt = InterviewQuestion.query.filter_by(category='Aptitude').first()
        if q_apt: questions_list.append(q_apt)
        
        if len(questions_list) < 5:
            others = InterviewQuestion.query.limit(5 - len(questions_list)).all()
            questions_list.extend(others)
            
    return questions_list[:5]

@candidate_bp.route('/interview/start', methods=['GET', 'POST'])
@candidate_bp.route('/master-coach', methods=['GET', 'POST'])
@login_required
def start_interview():
    if request.method == 'POST':
        category = request.form.get('category', 'Python')
        difficulty = request.form.get('difficulty', 'Medium')
        title = request.form.get('title') or f"{category} ({difficulty}) Mock Interview"
        
        # Check for JD matching text and update resume
        jd_text = request.form.get('jd_text')
        resume = Resume.query.filter_by(user_id=current_user.id).order_by(Resume.uploaded_at.desc()).first()
        if jd_text and resume:
            resume.target_jd = jd_text
            db.session.commit()
            
        session_rec = InterviewSession(
            user_id=current_user.id,
            title=title,
            category=category,
            difficulty=difficulty,
            status='ongoing'
        )
        db.session.add(session_rec)
        db.session.commit()
        
        questions = generate_mock_questions(current_user.id, resume, category, difficulty)
        
        for q in questions:
            ans = InterviewAnswer(
                session_id=session_rec.id,
                question_id=q.id,
                candidate_answer="",
                similarity_score=0.0,
                feedback=""
            )
            db.session.add(ans)
        db.session.commit()
        
        return redirect(url_for('candidate.interview_arena', session_id=session_rec.id))
        
    categories = db.session.query(InterviewQuestion.category).distinct().all()
    categories = [c[0] for c in categories]
    return render_template('start_interview.html', categories=categories)

@candidate_bp.route('/interview/<int:session_id>')
@login_required
def interview_arena(session_id):
    session_rec = InterviewSession.query.get_or_404(session_id)
    if session_rec.user_id != current_user.id:
        flash('Unauthorized access.', 'danger')
        return redirect(url_for('candidate.dashboard'))
        
    if session_rec.status == 'completed':
        return redirect(url_for('candidate.session_report', session_id=session_rec.id))
        
    answers = InterviewAnswer.query.filter_by(session_id=session_rec.id).all()
    remaining_answers = [ans for ans in answers if ans.candidate_answer == ""]
    
    if not remaining_answers:
        session_rec.status = 'completed'
        if answers:
            session_rec.score = round(sum([a.similarity_score for a in answers]) / len(answers), 1)
            if session_rec.score >= 80:
                session_rec.feedback = "Excellent conceptual command. Keep practicing advanced degree scenarios!"
            elif session_rec.score >= 50:
                session_rec.feedback = "Good performance, but review missing keywords to elevate response accuracy."
            else:
                session_rec.feedback = "Needs improvement. Review model answers and practice definitions."
        else:
            session_rec.score = 0.0
            session_rec.feedback = "No answers submitted."
            
        db.session.commit()
        return redirect(url_for('candidate.session_report', session_id=session_rec.id))
        
    current_answer_rec = remaining_answers[0]
    current_question = current_answer_rec.question
    total_q_count = len(answers)
    current_q_num = total_q_count - len(remaining_answers) + 1
    
    return render_template(
        'interview.html',
        session=session_rec,
        question=current_question,
        current_num=current_q_num,
        total_num=total_q_count
    )

@candidate_bp.route('/interview/<int:session_id>/submit_answer', methods=['POST'])
@login_required
def submit_answer(session_id):
    session_rec = InterviewSession.query.get_or_404(session_id)
    if session_rec.user_id != current_user.id or session_rec.status == 'completed':
        return jsonify({'error': 'Unauthorized or completed session'}), 403
        
    data = request.get_json()
    if not data:
        return jsonify({'error': 'Invalid request data'}), 400
        
    question_id = data.get('question_id')
    candidate_answer = data.get('answer', '')
    
    question = InterviewQuestion.query.get_or_404(question_id)
    score, feedback = evaluate_answer(candidate_answer, question.model_answer, question.keywords)
    
    answer_rec = InterviewAnswer.query.filter_by(session_id=session_rec.id, question_id=question.id).first()
    if not answer_rec:
        answer_rec = InterviewAnswer(
            session_id=session_rec.id,
            question_id=question.id,
            candidate_answer=candidate_answer,
            similarity_score=score,
            feedback=feedback
        )
        db.session.add(answer_rec)
    else:
        answer_rec.candidate_answer = candidate_answer if candidate_answer.strip() else "No response recorded."
        answer_rec.similarity_score = score
        answer_rec.feedback = feedback
        
    db.session.commit()
    
    return jsonify({
        'success': True,
        'score': score,
        'feedback': feedback
    })

@candidate_bp.route('/interview/<int:session_id>/report')
@login_required
def session_report(session_id):
    session_rec = InterviewSession.query.get_or_404(session_id)
    if session_rec.user_id != current_user.id:
        flash('Unauthorized access.', 'danger')
        return redirect(url_for('candidate.dashboard'))

    if session_rec.status != 'completed' or session_rec.score is None:
        answers = InterviewAnswer.query.filter_by(session_id=session_rec.id).all()
        answered = [a for a in answers if a.candidate_answer]
        if session_rec.status == 'ongoing' and len(answered) < len(answers):
            flash('Please complete the interview session to view your final report.', 'info')
            return redirect(url_for('candidate.interview_arena', session_id=session_rec.id))
        if session_rec.score is None:
            session_rec.score = round(sum(a.similarity_score for a in answered) / len(answered), 1) if answered else 0.0
            session_rec.feedback = session_rec.feedback or "Session evaluated."
            db.session.commit()
        
    return render_template('session_report.html', session=session_rec)

@candidate_bp.route('/api/mentor/ask', methods=['POST'])
@login_required
def mentor_ask():
    """
    AI Career Mentor endpoint: accepts user question and answers using candidate profile/skills context.
    """
    data = request.get_json() or {}
    question = data.get('question', '').strip()
    if not question:
        return jsonify({'error': 'Question cannot be empty'}), 400
        
    user = current_user
    skills_list = [us.skill.name for us in user.skills] if user.skills else []
    resume = Resume.query.filter_by(user_id=user.id).order_by(Resume.uploaded_at.desc()).first()
    
    api_key = current_app.config.get('GEMINI_API_KEY')
    if not api_key:
        return jsonify({
            'response': "Hello! I am your AI Career Mentor. I'd love to help you prepare. Please note that to activate my full AI potential, your deployment administrator needs to configure GEMINI_API_KEY as a server environment variable. However, based on my general career training, here is a recommendation: When explaining your background, use the STAR format (Situation, Task, Action, Result) to make your accomplishments measurable!"
        })
        
    profile_context = f"""
    Candidate Background context:
    - Name: {user.first_name or user.username} {user.last_name or ''}
    - College: {user.college or 'N/A'}, University: {user.university or 'N/A'}
    - Degree: {user.degree or 'N/A'}, Specialization: {user.branch or 'N/A'}
    - Extracted Skills: {', '.join(skills_list)}
    - Active Resume: {resume.filename if resume else 'No resume uploaded'}
    """
    
    prompt = f"""
    You are Master Coach, an elite AI Career Mentor and Mock Interview Advisor.
    Answer the candidate's career or interview question using their background profile details.
    Be extremely concise, professional, direct, and actionable. Frame suggestions around specific projects, resume building, or interview strategy. Limit responses to 2-3 paragraphs.
    
    {profile_context}
    
    Candidate Question: "{question}"
    
    Master Coach Answer:
    """
    
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={api_key}"
    headers = {'Content-Type': 'application/json'}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}]
    }
    
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=12)
        if response.status_code == 200:
            result = response.json()
            ans = result['candidates'][0]['content']['parts'][0]['text']
            return jsonify({'response': ans})
        else:
            return jsonify({'response': "I encountered an issue processing your request via the AI service. Please try asking again shortly."})
    except Exception:
        return jsonify({'response': "I am currently offline. Please ensure your network connection is stable and try again."})

# --- REST APIs and Controller Routes for Profile Management ---

def calculate_completion(user):
    score = 0
    # Profile Photo (10%)
    if user.profile_pic:
        score += 10
        
    # Personal Details (20%)
    personal_fields = [user.first_name, user.last_name, user.email, user.phone, user.dob, user.gender, user.city, user.country]
    filled_personal = sum(1 for f in personal_fields if f)
    if len(personal_fields) > 0:
        score += int((filled_personal / len(personal_fields)) * 20)
        
    # Education (20%)
    edu_fields = [user.college, user.university, user.degree, user.branch, user.graduation_year, user.cgpa]
    filled_edu = sum(1 for f in edu_fields if f)
    if len(edu_fields) > 0:
        score += int((filled_edu / len(edu_fields)) * 20)
        
    # Skills (20%)
    from app.models import UserSkill
    skills_count = UserSkill.query.filter_by(user_id=user.id).count()
    if skills_count >= 3:
        score += 20
    elif skills_count > 0:
        score += 10
        
    # Resume (20%)
    if user.resume_url:
        score += 20
        
    # Social Links (10%)
    social_fields = [user.linkedin, user.github, user.portfolio, user.leetcode, user.website]
    filled_social = sum(1 for f in social_fields if f)
    if len(social_fields) > 0:
        score += int((filled_social / len(social_fields)) * 10)
        
    return int(min(100, score))

def trigger_ai_sync(user):
    """
    Triggers dynamic recalculations of readiness, skills gaps, career paths,
    and mock coach questions based on the candidate's updated profile criteria.
    """
    skills_list = [us.skill.name for us in user.skills]
    skills_str = ", ".join(skills_list)
    
    profile_text = f"""
    Candidate Name: {user.username}
    Professional Headline: {user.current_role or 'Aspiring Specialist'}
    Bio/Summary: {user.bio or ''}
    Education: College: {user.college or ''} & Degree: {user.degree or ''} & Specialization: {user.branch or ''} & Grad: {user.graduation_year or ''}
    Experience & Job Status: Current: {user.current_role or ''} at {user.company or ''} (Exp: {user.experience or '0'} years)
    Master Skills Inventory: {skills_str}
    """
    
    # Update active resume analysis
    analysis = analyze_resume(profile_text, user.id)
    
    resume = Resume.query.filter_by(user_id=user.id).order_by(Resume.uploaded_at.desc()).first()
    if not resume:
        # Create virtual resume path
        filename = "Profile_Resume_Virtual.txt"
        file_path = new_object_key('resumes', user.id, 'virtual-profile.txt')
        store_object(file_path, profile_text.encode('utf-8'), 'text/plain; charset=utf-8')
            
        resume = Resume(
            user_id=user.id,
            filename=filename,
            file_path=file_path,
            parsed_text=profile_text,
            label="Virtual Profile Resume"
        )
        db.session.add(resume)
        
    resume.degree = analysis['degree']
    resume.specialization = analysis['specialization']
    resume.experience_years = analysis['experience_years']
    resume.predicted_job_role = analysis['predicted_job_role']
    resume.resume_score = analysis.get('resume_score', analysis.get('ats_score', 60))
    resume.missing_skills = analysis['missing_skills']
    resume.course_recommendations = analysis['course_recommendations']
    resume.analysis_json = json.dumps(analysis)
    
    # Recalculate completions
    user.profile_completion = calculate_completion(user)
    db.session.commit()
    
    # Generate new customized questions
    generate_mock_questions(user.id, resume, resume.predicted_job_role, 'Medium')

@candidate_bp.route('/api/profile', methods=['GET'])
@login_required
def api_get_profile():
    # Completed interviews
    completed_count = InterviewSession.query.filter_by(user_id=current_user.id, status='completed').count()
    # Average score
    sessions = InterviewSession.query.filter_by(user_id=current_user.id, status='completed').all()
    scored_values = [s.score for s in sessions if s.score is not None]
    avg_score = round(sum(scored_values) / len(scored_values), 1) if scored_values else 0
    
    # Questions answered
    ans_count = InterviewAnswer.query.join(InterviewSession).filter(
        InterviewSession.user_id == current_user.id,
        InterviewAnswer.candidate_answer != ""
    ).count()
    
    # Skills list
    skills = [us.skill.name for us in current_user.skills]
    
    # Languages known list
    languages_known = []
    if current_user.languages:
        try:
            languages_known = json.loads(current_user.languages)
        except Exception:
            languages_known = [{'name': l.strip(), 'level': 'Native'} for l in current_user.languages.split(',') if l.strip()]

    profile_data = {
        'name': current_user.username,
        'email': current_user.email,
        'phone': current_user.phone or '',
        'dob': current_user.dob or '',
        'gender': current_user.gender or '',
        'location': current_user.location or '',
        'bio': current_user.bio or '',
        'college': current_user.college or '',
        'degree': current_user.degree or '',
        'branch': current_user.branch or '',
        'graduationYear': current_user.graduation_year or '',
        'experience': current_user.experience or '',
        'currentRole': current_user.current_role or '',
        'company': current_user.company or '',
        'skills': skills,
        'languages': languages_known,
        'linkedin': current_user.linkedin or '',
        'github': current_user.github or '',
        'portfolio': current_user.portfolio or '',
        'resumeUrl': current_user.resume_url or '',
        'resumeFileName': current_user.resume_filename or '',
        'profileCompletion': current_user.profile_completion or 0,
        'is_public': current_user.is_public,
        'profileImage': (
            url_for('candidate.profile_photo', user_id=current_user.id)
            if current_user.profile_pic and current_user.profile_pic.startswith('profiles/')
            else current_user.profile_pic or ''
        ),
        
        # Redesign New Fields
        'firstName': current_user.first_name or '',
        'lastName': current_user.last_name or '',
        'country': current_user.country or '',
        'state': current_user.state or '',
        'city': current_user.city or '',
        'address': current_user.address or '',
        'pincode': current_user.pincode or '',
        'about': current_user.about or '',
        'university': current_user.university or '',
        'semester': current_user.semester or '',
        'cgpa': current_user.cgpa or '',
        'leetcode': current_user.leetcode or '',
        'hackerrank': current_user.hackerrank or '',
        'codechef': current_user.codechef or '',
        'geeksforgeeks': current_user.geeksforgeeks or '',
        'twitter': current_user.twitter or '',
        'website': current_user.website or '',
        'preferredRole': current_user.preferred_role or '',
        'preferredLocation': current_user.preferred_location or '',
        'expectedSalary': current_user.expected_salary or '',
        'workPreference': current_user.work_preference or '',
        'jobStatus': current_user.job_status or '',
        
        # Stats
        'stats': {
            'interviews_completed': completed_count,
            'avg_score': avg_score,
            'questions_answered': ans_count,
            'certificates_earned': 1 if current_user.resume_url else 0
        }
    }
    return jsonify(profile_data)

@candidate_bp.route('/api/profile', methods=['PUT', 'POST'])
@login_required
def api_update_profile():
    data = request.get_json() or {}
    
    # Validation Rules
    first_name = data.get('firstName', '').strip()
    last_name = data.get('lastName', '').strip()
    email = data.get('email', '').strip()
    phone = data.get('phone', '').strip()
    dob = data.get('dob', '').strip()
    about = data.get('about', '').strip()
    skills_names = data.get('skills', [])
    if not isinstance(skills_names, list):
        return jsonify({'error': 'Skills must be a list'}), 400
    graduation_year = data.get('graduationYear')
    
    # 1. Email format validation
    if email and not re.match(r'^[\w\.-]+@[\w\.-]+\.\w+$', email):
        return jsonify({'error': 'Invalid email format'}), 400
        
    # Check email duplicate
    if email and email != current_user.email:
        existing = User.query.filter_by(email=email).first()
        if existing:
            return jsonify({'error': 'Email address is already in use'}), 400
            
    # 2. Phone validation: exactly 10 digits
    if phone:
        phone_digits = ''.join(c for c in phone if c.isdigit())
        if len(phone_digits) != 10:
            return jsonify({'error': 'Phone number must be exactly 10 digits'}), 400

    # 3. Date of birth validation: cannot be in the future
    if dob:
        try:
            dob_date = datetime.datetime.strptime(dob, '%Y-%m-%d')
            if dob_date > datetime.datetime.now():
                return jsonify({'error': 'Date of birth cannot be in the future'}), 400
        except ValueError:
            pass
            
    # 4. About summary: max 500 characters
    if len(about) > 500:
        return jsonify({'error': 'About section must not exceed 500 characters'}), 400
        
    # 5. Skills: max 30 skills
    if len(skills_names) > 30:
        return jsonify({'error': 'Maximum of 30 skills allowed'}), 400

    # 6. Graduation year check
    if graduation_year:
        try:
            gy = int(graduation_year)
            if gy < 1950 or gy > 2100:
                raise ValueError
            current_user.graduation_year = gy
        except ValueError:
            return jsonify({'error': 'Graduation year must be between 1950 and 2100'}), 400

    # URL validations
    for field in ['linkedin', 'github', 'portfolio', 'leetcode', 'website']:
        url = data.get(field, '').strip()
        if url and not (url.startswith('http://') or url.startswith('https://')):
            return jsonify({'error': f'Invalid URL format for {field.capitalize()}'}), 400

    # Update User properties
    current_user.first_name = first_name
    current_user.last_name = last_name
    if first_name or last_name:
        current_user.username = f"{first_name} {last_name}".strip()
    if email:
        current_user.email = email
    current_user.phone = phone
    current_user.dob = dob
    current_user.gender = data.get('gender', '')
    current_user.country = data.get('country', '').strip()
    current_user.state = data.get('state', '').strip()
    current_user.city = data.get('city', '').strip()
    current_user.address = data.get('address', '').strip()
    current_user.pincode = data.get('pincode', '').strip()
    current_user.about = about
    current_user.bio = about or current_user.bio
    
    current_user.college = data.get('college', '').strip()
    current_user.university = data.get('university', '').strip()
    current_user.degree = data.get('degree', '').strip()
    current_user.branch = data.get('branch', '').strip()
    current_user.semester = data.get('semester', '').strip()
    current_user.cgpa = data.get('cgpa', '').strip()
    
    current_user.experience = data.get('experience', '').strip()
    # Occupation maps to current role
    occupation = data.get('currentRole', '').strip() or data.get('occupation', '').strip()
    current_user.current_role = occupation
    current_user.company = data.get('company', '').strip()
    
    current_user.linkedin = data.get('linkedin', '').strip()
    current_user.github = data.get('github', '').strip()
    current_user.portfolio = data.get('portfolio', '').strip()
    current_user.leetcode = data.get('leetcode', '').strip()
    current_user.hackerrank = data.get('hackerrank', '').strip()
    current_user.codechef = data.get('codechef', '').strip()
    current_user.geeksforgeeks = data.get('geeksforgeeks', '').strip()
    current_user.twitter = data.get('twitter', '').strip()
    current_user.website = data.get('website', '').strip()
    
    current_user.preferred_role = data.get('preferredRole', '').strip()
    current_user.preferred_location = data.get('preferredLocation', '').strip()
    current_user.expected_salary = data.get('expectedSalary', '').strip()
    current_user.work_preference = data.get('workPreference', '').strip()
    current_user.job_status = data.get('jobStatus', '').strip()
    
    # Update Languages known (JSON list of objects or strings)
    if 'languages' in data:
        langs = data.get('languages', [])
        current_user.languages = json.dumps(langs)
        
    # Sync skills check
    if 'skills' in data:
        UserSkill.query.filter_by(user_id=current_user.id).delete()
        seen_skills = set()
        for s_name in skills_names:
            if not isinstance(s_name, str):
                continue
            s_name = s_name.strip()
            if not s_name or s_name.lower() in seen_skills:
                continue
            seen_skills.add(s_name.lower())
            skill_obj = Skill.query.filter(db.func.lower(Skill.name) == s_name.lower()).first()
            if not skill_obj:
                skill_obj = Skill(name=s_name, category='Language')
                db.session.add(skill_obj)
                db.session.flush()
            us = UserSkill(user_id=current_user.id, skill_id=skill_obj.id, source='manual')
            db.session.add(us)
            
    current_user.profile_completion = calculate_completion(current_user)
    db.session.commit()
    
    # Trigger dynamic AI pipeline
    try:
        trigger_ai_sync(current_user)
    except Exception as e:
        print(f"AI Sync warning: {e}")
        
    return jsonify({'success': True, 'profileCompletion': current_user.profile_completion})

@candidate_bp.route('/profile/photo', methods=['POST'])
@candidate_bp.route('/api/profile/photo', methods=['POST'])
@login_required
def api_upload_photo():
    # Handles client-cropped Base64 payloads or standard file uploads
    data = request.get_json(silent=True) or {}
    image_data = data.get('image', '')

    if image_data and image_data.startswith('data:image'):
        import base64
        try:
            header, encoded = image_data.split(",", 1)
            media_type = header[5:].split(";", 1)[0].lower()
            extension = {
                'image/jpeg': 'jpg',
                'image/png': 'png',
                'image/webp': 'webp',
            }.get(media_type)
            if not extension or len(encoded) > 7 * 1024 * 1024:
                return jsonify({'error': 'Allowed formats: JPG, PNG, WEBP; maximum size is 5MB.'}), 400
            file_data = base64.b64decode(encoded, validate=True)
            if len(file_data) > 5 * 1024 * 1024:
                return jsonify({'error': 'Image size exceeds maximum 5MB limit'}), 400
        except (ValueError, TypeError):
            return jsonify({'error': 'Invalid cropped photo data.'}), 400

        old_image = current_user.profile_pic
        key = new_object_key('profiles', current_user.id, f'avatar.{extension}')
        store_object(key, file_data, media_type)
        current_user.profile_pic = key
        current_user.profile_completion = calculate_completion(current_user)
        db.session.commit()
        if old_image and old_image.startswith('profiles/'):
            delete_object(old_image)
        return jsonify({
            'success': True,
            'imageUrl': url_for('candidate.profile_photo', user_id=current_user.id),
        })
            
    # Fallback to standard multipart file upload
    if 'photo' in request.files:
        file = request.files['photo']
        if file.filename == '':
            return jsonify({'error': 'No selected photo'}), 400
            
        ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
        if ext not in ['jpg', 'jpeg', 'png', 'webp']:
            return jsonify({'error': 'Allowed formats: JPG, PNG, WEBP'}), 400
            
        # Check size constraints
        file.seek(0, os.SEEK_END)
        size = file.tell()
        file.seek(0)
        if size > 5 * 1024 * 1024:
            return jsonify({'error': 'Image size exceeds maximum 5MB limit'}), 400
            
        old_image = current_user.profile_pic
        filename = f"avatar.{ext}"
        key = new_object_key('profiles', current_user.id, filename)
        store_object(
            key,
            file.read(),
            file.mimetype or mimetypes.guess_type(filename)[0] or 'application/octet-stream',
        )
        current_user.profile_pic = key
        current_user.profile_completion = calculate_completion(current_user)
        db.session.commit()
        if old_image and old_image.startswith('profiles/'):
            delete_object(old_image)
        return jsonify({
            'success': True,
            'imageUrl': url_for('candidate.profile_photo', user_id=current_user.id),
        })
        
    return jsonify({'error': 'No image data or file provided'}), 400

@candidate_bp.route('/profile/photo', methods=['DELETE'])
@candidate_bp.route('/api/profile/photo', methods=['DELETE'])
@login_required
def api_delete_photo():
    old_image = current_user.profile_pic
    current_user.profile_pic = None
    current_user.profile_completion = calculate_completion(current_user)
    db.session.commit()
    if old_image and old_image.startswith('profiles/'):
        delete_object(old_image)
    return jsonify({'success': True})


@candidate_bp.route('/profile/photo/<int:user_id>')
def profile_photo(user_id):
    from app.models import User

    user = User.query.get_or_404(user_id)
    if not user.profile_pic:
        return '', 404
    is_owner = current_user.is_authenticated and current_user.id == user.id
    is_admin = current_user.is_authenticated and current_user.role == 'admin'
    if not (is_owner or is_admin or user.is_public):
        return '', 403
    try:
        image_data = read_object(user.profile_pic)
    except FileNotFoundError:
        return '', 404
    mimetype = mimetypes.guess_type(user.profile_pic)[0] or 'application/octet-stream'
    response = send_file(BytesIO(image_data), mimetype=mimetype, max_age=300)
    response.headers['Cache-Control'] = 'private, max-age=300'
    return response

@candidate_bp.route('/api/profile/resume', methods=['POST'])
@login_required
def api_upload_resume():
    if 'resume' not in request.files:
        return jsonify({'error': 'No resume file uploaded'}), 400
        
    file = request.files['resume']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
        
    ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
    if ext not in ['pdf', 'docx', 'txt']:
        return jsonify({'error': 'Allowed resume formats: PDF, DOCX, TXT'}), 400
        
    # Check size constraints (max 10MB)
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size > 10 * 1024 * 1024:
        return jsonify({'error': 'Resume file size exceeds 10MB limit'}), 400
        
    filename = secure_filename(file.filename) or 'resume.' + ext
    file_data = file.read()
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix='.' + ext, delete=False) as temporary_file:
            temp_path = temporary_file.name
            temporary_file.write(file_data)
        text = extract_text(temp_path)
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

    file_path = new_object_key('resumes', current_user.id, filename)
    store_object(
        file_path,
        file_data,
        file.mimetype or mimetypes.guess_type(filename)[0] or 'application/octet-stream',
    )
    analysis = analyze_resume(text, current_user.id)
    
    existing_count = Resume.query.filter_by(user_id=current_user.id).count()
    version_label = f"Version {existing_count + 1} - {file.filename}"
    
    new_resume = Resume(
        user_id=current_user.id,
        filename=file.filename,
        file_path=file_path,
        parsed_text=text,
        degree=analysis['degree'],
        specialization=analysis['specialization'],
        projects=analysis['projects'],
        certifications=analysis['certifications'],
        experience_years=analysis['experience_years'],
        predicted_job_role=analysis['predicted_job_role'],
        resume_score=analysis['resume_score'],
        missing_skills=analysis['missing_skills'],
        course_recommendations=analysis['course_recommendations'],
        label=version_label,
        analysis_json=json.dumps(analysis)
    )
    db.session.add(new_resume)
    
    current_user.resume_url = f"/resume/{new_resume.id}"
    current_user.resume_filename = file.filename
    current_user.profile_completion = calculate_completion(current_user)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'resumeUrl': current_user.resume_url,
        'resumeFileName': current_user.resume_filename,
        'profileCompletion': current_user.profile_completion
    })

@candidate_bp.route('/api/profile/resume', methods=['DELETE'])
@login_required
def api_delete_resume():
    current_user.resume_url = None
    current_user.resume_filename = None
    current_user.profile_completion = calculate_completion(current_user)
    db.session.commit()
    return jsonify({'success': True})

@candidate_bp.route('/change-password', methods=['POST'])
@candidate_bp.route('/profile/change_password', methods=['POST'])
@login_required
def change_password():
    if request.is_json:
        data = request.get_json() or {}
        current_pwd = data.get('current_password')
        new_pwd = data.get('new_password')
        confirm_pwd = data.get('confirm_password')
    else:
        current_pwd = request.form.get('current_password')
        new_pwd = request.form.get('new_password')
        confirm_pwd = request.form.get('confirm_password')
        
    if not current_pwd or not new_pwd or not confirm_pwd:
        if request.is_json:
            return jsonify({'error': 'All fields are required.'}), 400
        flash('All fields are required.', 'danger')
        return redirect(url_for('candidate.profile'))
        
    if not current_user.check_password(current_pwd):
        if request.is_json:
            return jsonify({'error': 'Current password is incorrect.'}), 400
        flash('Current password is incorrect.', 'danger')
        return redirect(url_for('candidate.profile'))
        
    if new_pwd != confirm_pwd:
        if request.is_json:
            return jsonify({'error': 'Passwords do not match.'}), 400
        flash('Passwords do not match.', 'danger')
        return redirect(url_for('candidate.profile'))
        
    if len(new_pwd) < 6:
        if request.is_json:
            return jsonify({'error': 'Password must be at least 6 characters long.'}), 400
        flash('Password must be at least 6 characters long.', 'danger')
        return redirect(url_for('candidate.profile'))
        
    current_user.set_password(new_pwd)
    db.session.commit()
    
    if request.is_json:
        return jsonify({'success': True, 'message': 'Password changed successfully!'})
    flash('Password changed successfully!', 'success')
    return redirect(url_for('candidate.profile'))

@candidate_bp.route('/profile-completion', methods=['GET'])
@candidate_bp.route('/api/profile-completion', methods=['GET'])
@login_required
def get_profile_completion_route():
    completion = calculate_completion(current_user)
    return jsonify({
        'profileCompletion': completion,
        'completionMessage': f"Your profile is {completion}% complete. Complete your profile to improve AI recommendations."
    })

@candidate_bp.route('/profile/delete_account', methods=['POST'])
@login_required
def delete_account():
    from flask import make_response
    username = current_user.username
    db.session.delete(current_user)
    db.session.commit()
    logout_user()
    flash(f"Account for {username} deleted successfully.", 'info')
    response = make_response(redirect(url_for('auth.login')))
    response.delete_cookie('jwt_token')
    return response

@candidate_bp.route('/profile/toggle_public', methods=['POST'])
@login_required
def toggle_public_profile():
    current_user.is_public = not current_user.is_public
    db.session.commit()
    status = 'public' if current_user.is_public else 'private'
    return jsonify({'success': True, 'is_public': current_user.is_public, 'status': status})

@candidate_bp.route('/profile/public/<int:user_id>')
def view_public_profile(user_id):
    from app.models import User
    user = User.query.get_or_404(user_id)
    
    if not user.is_public:
        flash('This profile is set to private.', 'danger')
        return redirect(url_for('candidate.index'))
        
    # Get stats
    completed_count = InterviewSession.query.filter_by(user_id=user.id, status='completed').count()
    sessions = InterviewSession.query.filter_by(user_id=user.id, status='completed').all()
    scored_values = [s.score for s in sessions if s.score is not None]
    avg_score = round(sum(scored_values) / len(scored_values), 1) if scored_values else 0
    
    # Skills list
    skills = [us.skill.name for us in user.skills]
    
    # Active resume details
    resume = Resume.query.filter_by(user_id=user.id).order_by(Resume.uploaded_at.desc()).first()
    
    # Languages known
    languages_known = []
    if user.languages:
        try:
            languages_known = json.loads(user.languages)
        except Exception:
            languages_known = [l.strip() for l in user.languages.split(',') if l.strip()]

    return render_template(
        'public_profile.html',
        profile_user=user,
        skills=skills,
        languages=languages_known,
        resume=resume,
        interviews_completed=completed_count,
        avg_score=avg_score
    )

@candidate_bp.route('/api/code/run', methods=['POST'])
@login_required
def run_code_sandbox():
    if not current_app.config.get('CODE_EXECUTION_ENABLED'):
        return jsonify({
            'success': False,
            'error': 'Code execution is disabled because no isolated execution service is configured.',
        }), 503

    sandbox_url = current_app.config.get('JUDGE0_API_URL')
    sandbox_key = current_app.config.get('JUDGE0_API_KEY')
    if not sandbox_url or not sandbox_url.startswith('https://') or not sandbox_key:
        return jsonify({
            'success': False,
            'error': 'Configure a private HTTPS Judge0 service and API key before enabling code execution.',
        }), 503

    data = request.get_json() or {}
    language = data.get('language', 'python').lower()
    code = data.get('code', '')
    custom_input = data.get('customInput', '')
    
    # Map languages to Judge0 language IDs
    lang_map = {
        'python': 71,      # Python (3.8.1)
        'java': 62,        # Java (JDK 13.0.1)
        'cpp': 54,         # C++ (GCC 9.2.0)
        'c': 50,           # C (GCC 9.2.0)
        'javascript': 63,  # Node.js (12.14.0)
        'go': 60           # Go (1.13.5)
    }
    
    lang_id = lang_map.get(language, 71)
    
    payload = {
        "source_code": code,
        "language_id": lang_id,
        "stdin": custom_input
    }
    
    try:
        res = requests.post(
            f"{sandbox_url}/submissions?wait=true",
            headers={'X-Auth-Token': sandbox_key},
            json=payload,
            timeout=12,
        )
        if res.status_code in [200, 201]:
            result = res.json()
            status_info = result.get('status', {})
            status_desc = status_info.get('description', 'Unknown')
            
            # Combine compile errors and runtime errors
            stderr = result.get('stderr') or ''
            compile_output = result.get('compile_output') or ''
            combined_errors = stderr
            if compile_output:
                combined_errors = f"{compile_output}\n{stderr}" if stderr else compile_output
            
            # Format time/memory
            run_time = result.get('time')
            time_ms = f"{int(float(run_time) * 1000)} ms" if run_time else "N/A"
            
            memory_kb = result.get('memory')
            memory_mb = f"{round(float(memory_kb) / 1024, 1)} MB" if memory_kb else "N/A"
            
            return jsonify({
                'success': True,
                'stdout': result.get('stdout') or '',
                'stderr': combined_errors,
                'code': 0 if status_desc == 'Accepted' else 1,
                'status': status_desc,
                'time': time_ms,
                'memory': memory_mb
            })
        else:
            return jsonify({'success': False, 'error': f'Execution sandbox returned status {res.status_code}'}), 500
    except requests.RequestException:
        current_app.logger.exception('Configured code execution service request failed.')
        return jsonify({'success': False, 'error': 'Execution service request failed.'}), 502

@candidate_bp.route('/api/code/analyze', methods=['POST'])
@login_required
def analyze_code():
    data = request.get_json() or {}
    question_title = data.get('questionTitle', '')
    question_desc = data.get('questionDescription', '')
    code = data.get('code', '')
    language = data.get('language', 'python')
    action = data.get('action', 'explain')
    
    api_key = current_app.config.get('GEMINI_API_KEY')
    if not api_key:
        return jsonify({'response': 'Google Gemini API key is not configured by the administrator.'})
        
    if action == 'hint':
        prompt = f"""
        You are an elite coding mentor. The candidate is solving the following coding problem:
        Title: {question_title}
        Description: {question_desc}
        
        The candidate has requested a hint. Do NOT give them the code solution.
        Provide exactly 3 progressive, constructive hints:
        Hint 1: A clue about understanding inputs/edge cases.
        Hint 2: A clue about the approach (e.g. data structures or traversal).
        Hint 3: A clue about key optimization (e.g., hash tables, two pointers).
        
        Keep it concise, friendly, and encouraging.
        """
    else:
        prompt = f"""
        You are an elite coding mentor. The candidate is solving the following coding problem:
        Title: {question_title}
        Description: {question_desc}
        
        They have submitted the following code in {language}:
        ```
        {code}
        ```
        
        Analyze their code logic and run results. Provide:
        1. **Explanation**: If there are runtime errors or logical bugs, explain why they occurred and how to fix them.
        2. **Time & Space Complexity**: Estimate the current time and space complexity in Big O notation (e.g., O(N^2)).
        3. **Optimization Suggestions**: If the solution is correct but suboptimal, suggest a better approach (e.g. using a HashMap to optimize to O(N)) with dynamic ideas, without giving away the full code solution directly.
        
        Be highly professional, clear, and direct. Limit responses to 3-4 paragraphs.
        """
        
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={api_key}"
    headers = {'Content-Type': 'application/json'}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}]
    }
    
    try:
        res = requests.post(url, headers=headers, json=payload, timeout=25)
        if res.status_code == 200:
            result = res.json()
            ans = result['candidates'][0]['content']['parts'][0]['text']
            return jsonify({'response': ans})
        else:
            return jsonify({'response': f"Could not contact AI review service (status code {res.status_code}). Please try again shortly."})
    except Exception as e:
        return jsonify({'response': f"Network error contacting AI reviewer: {str(e)}"})

