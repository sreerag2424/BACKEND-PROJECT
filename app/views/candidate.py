import os
import re
import json
import datetime
import requests
import docx
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, current_app, session, send_file
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from app.models import db, Resume, Skill, UserSkill, InterviewSession, InterviewQuestion, InterviewAnswer
from app.resume_parser import extract_text, parse_skills_from_text, analyze_resume
from app.nlp_evaluator import evaluate_answer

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
            
    avg_category_scores = {cat: round(sum(scores)/len(scores), 1) for cat, scores in categories_scores.items()}
    
    # Recommendations
    recommendations = []
    for skill in missing_skills:
        recommendations.append({
            'skill': skill,
            'topic': f"Study {skill} syntax and common concepts.",
            'resource': f"Learn {skill} on freeCodeCamp / official docs."
        })
        
    return render_template(
        'dashboard.html',
        sessions=sessions[:5],  # last 5 sessions
        total_sessions=len(sessions),
        completed_sessions_count=len(completed_sessions),
        avg_score=round(sum([s.score for s in completed_sessions if s.score])/len([s for s in completed_sessions if s.score]), 1) if completed_sessions else 0,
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
        
    # Delete local file if it exists
    if os.path.exists(resume.file_path):
        try:
            os.remove(resume.file_path)
        except Exception:
            pass
            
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
        reply = "Interesting question! To get a customized AI answer, configure your GEMINI_API_KEY in the config file. Locally, I recommend structuring your bullet points around concrete accomplishments."
        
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

@candidate_bp.route('/resume/compare', methods=['GET', 'POST'])
@login_required
def resume_compare():
    """
    Resume Comparison: Select two resumes/versions and compare them side-by-side.
    """
    resumes = Resume.query.filter_by(user_id=current_user.id).order_by(Resume.uploaded_at.desc()).all()
    
    if request.method == 'POST':
        resume_a_id = request.form.get('resume_a')
        resume_b_id = request.form.get('resume_b')
        
        if not resume_a_id or not resume_b_id:
            flash("Please select two resumes to compare.", "warning")
            return redirect(url_for('candidate.resume_compare'))
            
        resume_a = Resume.query.get_or_404(resume_a_id)
        resume_b = Resume.query.get_or_404(resume_b_id)
        
        if resume_a.user_id != current_user.id or resume_b.user_id != current_user.id:
            flash("Unauthorized comparison.", "danger")
            return redirect(url_for('candidate.resume_compare'))
            
        analysis_a = json.loads(resume_a.analysis_json) if resume_a.analysis_json else {}
        analysis_b = json.loads(resume_b.analysis_json) if resume_b.analysis_json else {}
        
        # Fallbacks for empty analyses
        if not analysis_a: analysis_a = analyze_resume(resume_a.parsed_text, current_user.id)
        if not analysis_b: analysis_b = analyze_resume(resume_b.parsed_text, current_user.id)
        
        # Calculate comparison details
        score_a = analysis_a.get('ats_score') or resume_a.resume_score or 65
        score_b = analysis_b.get('ats_score') or resume_b.resume_score or 60
        
        skills_a = analysis_a.get('technical_skills', [])
        skills_b = analysis_b.get('technical_skills', [])
        
        common_skills = list(set(skills_a).intersection(set(skills_b)))
        only_a = list(set(skills_a) - set(skills_b))
        only_b = list(set(skills_b) - set(skills_a))
        
        # Heuristics for counts
        projects_a = len(resume_a.projects.split('\n')) if resume_a.projects else 2
        projects_b = len(resume_b.projects.split('\n')) if resume_b.projects else 2
        
        certs_a = len(resume_a.certifications.split(',')) if resume_a.certifications else 1
        certs_b = len(resume_b.certifications.split(',')) if resume_b.certifications else 1
        
        exp_a = analysis_a.get('experience_years') or resume_a.experience_years or 0.0
        exp_b = analysis_b.get('experience_years') or resume_b.experience_years or 0.0
        
        issues_a = analysis_a.get('formatting_issues', [])
        issues_b = analysis_b.get('formatting_issues', [])
        
        # Strengths & Weaknesses
        strengths_a = []
        weaknesses_a = []
        if score_a >= 80: strengths_a.append("Better ATS formatting optimization")
        if projects_a >= 3: strengths_a.append("Strong description depth for personal projects")
        if len(skills_a) >= 6: strengths_a.append("Broad technical keyword coverage")
        if not strengths_a: strengths_a.append("Good standard resume length")
        
        if only_b: weaknesses_a.append(f"Missing skills like {', '.join(only_b[:2])}")
        if len(issues_a) > 0: weaknesses_a.append(f"Has {len(issues_a)} minor formatting alignment style warnings")
        if not weaknesses_a: weaknesses_a.append("No critical ATS block errors found")
        
        strengths_b = []
        weaknesses_b = []
        if score_b >= 80: strengths_b.append("Better ATS formatting optimization")
        if projects_b >= 3: strengths_b.append("Strong description depth for personal projects")
        if len(skills_b) >= 6: strengths_b.append("Broad technical keyword coverage")
        if not strengths_b: strengths_b.append("Good standard resume length")
        
        if only_a: weaknesses_b.append(f"Missing skills like {', '.join(only_a[:2])}")
        if len(issues_b) > 0: weaknesses_b.append(f"Has {len(issues_b)} minor formatting alignment style warnings")
        if not weaknesses_b: weaknesses_b.append("No critical ATS block errors found")
        
        # Overall Winner
        if score_a >= score_b:
            winner_resume = resume_a
            winner_score = score_a
            loser_score = score_b
            winner_letter = "A"
        else:
            winner_resume = resume_b
            winner_score = score_b
            loser_score = score_a
            winner_letter = "B"
            
        results = {
            'score_a': score_a,
            'score_b': score_b,
            'skills_a_count': len(skills_a),
            'skills_b_count': len(skills_b),
            'projects_a': projects_a,
            'projects_b': projects_b,
            'certs_a': certs_a,
            'certs_b': certs_b,
            'exp_a': exp_a,
            'exp_b': exp_b,
            'issues_a_count': len(issues_a),
            'issues_b_count': len(issues_b),
            'common_skills': common_skills,
            'only_a': only_a,
            'only_b': only_b,
            'strengths_a': strengths_a[:3],
            'weaknesses_a': weaknesses_a[:2],
            'strengths_b': strengths_b[:3],
            'weaknesses_b': weaknesses_b[:2],
            'winner_resume': winner_resume,
            'winner_score': winner_score,
            'loser_score': loser_score,
            'winner_letter': winner_letter,
            'rec_a': f"Add missing certifications or technical terms like {', '.join(only_b[:2])} to increase compatibility score." if only_b else "Highlight measurable impacts and leadership initiatives in experience section.",
            'rec_b': f"Add missing certifications or technical terms like {', '.join(only_a[:2])} to increase compatibility score." if only_a else "Incorporate technical certifications and framework keywords."
        }
        
        return render_template(
            'resume_compare.html',
            resumes=resumes,
            resume_a=resume_a,
            resume_b=resume_b,
            analysis_a=analysis_a,
            analysis_b=analysis_b,
            compared=True,
            results=results
        )
        
    return render_template('resume_compare.html', resumes=resumes, compared=False)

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
            if re.search(r'\b' + re.escape(s.name) + r'\b', jd_text, re.IGNORECASE):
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
        file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(compiled_text)
            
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
        
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"Resume_Report_{current_user.username}.docx",
            mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )
        
    else:
        # PDF Report Generation (using ReportLab)
        from io import BytesIO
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
        story.append(Paragraph(f"Candidate: {analysis.get('name', current_user.username)} | Contact: {analysis.get('email', current_user.email)}", body_style))
        story.append(Spacer(1, 12))
        
        # Summary Table
        data = [
            [Paragraph("Resume Metric", bold_style), Paragraph("Extracted Details / Audit Score", bold_style)],
            [Paragraph("ATS compatibility Score", body_style), Paragraph(f"{analysis.get('ats_score')}% ({analysis.get('resume_ranking', 'B')})", bold_style)],
            [Paragraph("Detected Degree", body_style), Paragraph(analysis.get('degree', 'B.Tech'), body_style)],
            [Paragraph("Specialization", body_style), Paragraph(analysis.get('specialization', 'General'), body_style)],
            [Paragraph("Experience", body_style), Paragraph(f"{analysis.get('experience_years')} Years estimated", body_style)],
            [Paragraph("Salary Range Prediction", body_style), Paragraph(analysis.get('salary_prediction', 'N/A'), body_style)]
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
        story.append(Paragraph(analysis.get('ats_compatibility', 'Decent ATS structure.'), body_style))
        
        story.append(Paragraph("Actionable Suggestions", section_style))
        for sug in analysis.get('suggestions', []):
            story.append(Paragraph(f"• {sug}", body_style))
            
        story.append(Paragraph("Extracted Gaps & Gaps Roadmap", section_style))
        story.append(Paragraph(analysis.get('roadmap', 'Study core concepts.'), body_style))
        
        doc.build(story)
        buffer.seek(0)
        
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"Resume_Report_{current_user.username}.pdf",
            mimetype='application/pdf'
        )

@candidate_bp.route('/resume/<int:resume_id>/download_raw')
@login_required
def download_raw_resume(resume_id):
    from flask import send_file
    resume = Resume.query.get_or_404(resume_id)
    if resume.user_id != current_user.id:
        flash('Unauthorized access.', 'danger')
        return redirect(url_for('candidate.profile'))
    return send_file(resume.file_path, as_attachment=True, download_name=resume.filename)

# Maintain legacy mock generator functions unchanged
def generate_mock_questions(user_id, resume, category, difficulty):
    degree = resume.degree if resume else "B.Tech"
    specialization = resume.specialization if resume else "General Engineering"
    experience = resume.experience_years if resume else 0.0
    predicted_role = resume.predicted_job_role if resume else "Associate Systems Engineer"
    
    from app.models import User
    user = User.query.get(user_id)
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
                    for rq in raw_qs:
                        q = InterviewQuestion(
                            text=rq.get('text'),
                            category=rq.get('category'),
                            difficulty=rq.get('difficulty', difficulty),
                            model_answer=rq.get('model_answer'),
                            keywords=rq.get('keywords', '')
                        )
                        db.session.add(q)
                    db.session.commit()
                    questions_list = InterviewQuestion.query.order_by(InterviewQuestion.id.desc()).limit(5).all()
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
            'response': "Hello! I am your AI Career Mentor. I'd love to help you prepare. Please note that to activate my full AI potential, your administrator needs to configure the GEMINI_API_KEY. However, based on my general career training, here is a recommendation: When explaining your background, use the STAR format (Situation, Task, Action, Result) to make your accomplishments measurable!"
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
        file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], f"user_{user.id}_virtual.txt")
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(profile_text)
            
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
    resume.resume_score = analysis['ats_score']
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
    avg_score = round(sum([s.score for s in sessions if s.score])/len(sessions), 1) if sessions else 0
    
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
        'profileImage': current_user.profile_pic or '',
        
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
        for s_name in skills_names:
            s_name = s_name.strip()
            if not s_name:
                continue
            skill_obj = Skill.query.filter_by(name=s_name).first()
            if not skill_obj:
                skill_obj = Skill(name=s_name, category='Language')
                db.session.add(skill_obj)
                db.session.commit()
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
    data = request.get_json() or {}
    image_data = data.get('image', '')
    
    os.makedirs(os.path.join(current_app.root_path, 'static', 'uploads', 'avatars'), exist_ok=True)
    
    if image_data and image_data.startswith('data:image'):
        # Parse Base64 Image
        try:
            import base64
            header, encoded = image_data.split(",", 1)
            file_data = base64.b64decode(encoded)
            
            # Check maximum size 5MB
            if len(file_data) > 5 * 1024 * 1024:
                return jsonify({'error': 'Image size exceeds maximum 5MB limit'}), 400
                
            filename = f"avatar_{current_user.id}.webp"
            file_path = os.path.join(current_app.root_path, 'static', 'uploads', 'avatars', filename)
            with open(file_path, 'wb') as f:
                f.write(file_data)
                
            current_user.profile_pic = f"/static/uploads/avatars/{filename}"
            current_user.profile_completion = calculate_completion(current_user)
            db.session.commit()
            return jsonify({'success': True, 'imageUrl': current_user.profile_pic})
        except Exception as e:
            return jsonify({'error': f'Failed to process cropped photo: {e}'}), 500
            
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
            
        filename = f"avatar_{current_user.id}.{ext}"
        file_path = os.path.join(current_app.root_path, 'static', 'uploads', 'avatars', filename)
        file.save(file_path)
        
        current_user.profile_pic = f"/static/uploads/avatars/{filename}"
        current_user.profile_completion = calculate_completion(current_user)
        db.session.commit()
        return jsonify({'success': True, 'imageUrl': current_user.profile_pic})
        
    return jsonify({'error': 'No image data or file provided'}), 400

@candidate_bp.route('/profile/photo', methods=['DELETE'])
@candidate_bp.route('/api/profile/photo', methods=['DELETE'])
@login_required
def api_delete_photo():
    current_user.profile_pic = None
    current_user.profile_completion = calculate_completion(current_user)
    db.session.commit()
    return jsonify({'success': True})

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
        
    filename = secure_filename(f"user_{current_user.id}_{file.filename}")
    file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
    file.save(file_path)
    
    # Parse resume text & analyze
    text = extract_text(file_path)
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

@candidate_bp.route('/settings')
@login_required
def settings_redirect():
    return redirect(url_for('candidate.profile') + '#account-settings')

@candidate_bp.route('/profile/delete_account', methods=['POST'])
@login_required
def delete_account():
    username = current_user.username
    db.session.delete(current_user)
    db.session.commit()
    flash(f"Account for {username} deleted successfully.", 'info')
    return redirect(url_for('auth.logout'))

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
    avg_score = round(sum([s.score for s in sessions if s.score])/len(sessions), 1) if sessions else 0
    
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
        # Call Judge0 CE public endpoint
        res = requests.post("https://ce.judge0.com/submissions?wait=true", json=payload, timeout=12)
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
    except Exception as e:
        return jsonify({'success': False, 'error': f'Execution error: {str(e)}'}), 500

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

