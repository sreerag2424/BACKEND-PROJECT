import re
import os
import fitz  # PyMuPDF
import pdfplumber
import docx
import json
import requests
from flask import current_app
from app.models import db, Skill, UserSkill

def extract_text_from_pdf(file_path):
    """
    Extracts text from a PDF file using PyMuPDF (fitz) or pdfplumber as a fallback.
    """
    text = ""
    # Try PyMuPDF (fitz)
    try:
        doc = fitz.open(file_path)
        for page in doc:
            text += page.get_text()
        doc.close()
        if text.strip():
            return text
    except Exception as e:
        print(f"PyMuPDF extraction failed: {e}")
        
    # Try pdfplumber fallback
    try:
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                extracted = page.extract_text()
                if extracted:
                    text += extracted + "\n"
        if text.strip():
            return text
    except Exception as e:
        print(f"pdfplumber extraction failed: {e}")
        
    return text

def extract_text_from_docx(file_path):
    """
    Extracts text from a DOCX file using python-docx.
    """
    try:
        doc = docx.Document(file_path)
        fullText = []
        for para in doc.paragraphs:
            fullText.append(para.text)
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    fullText.append(cell.text)
        return '\n'.join(fullText)
    except Exception as e:
        print(f"Error reading docx: {e}")
        return ""

def extract_text_from_txt(file_path):
    """
    Extracts text from a TXT file with encoding fallback.
    """
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return f.read()
    except UnicodeDecodeError:
        try:
            with open(file_path, 'r', encoding='latin1') as f:
                return f.read()
        except Exception as e:
            print(f"Error reading txt with latin-1 fallback: {e}")
            return ""
    except Exception as e:
        print(f"Error reading txt file: {e}")
        return ""

def extract_text(file_path):
    """
    Dispatcher to extract text based on file extension.
    """
    ext = os.path.splitext(file_path)[1].lower()
    if ext == '.pdf':
        return extract_text_from_pdf(file_path)
    elif ext == '.docx':
        return extract_text_from_docx(file_path)
    elif ext in ['.txt', '.rtf']:
        return extract_text_from_txt(file_path)
    return ""

def parse_skills_from_text(text, user_id, persist_skills=True):
    """
    Scans the resume text against the database of master skills,
    identifies matching skills, and optionally associates them with the user.
    """
    if not text:
        return []
        
    # Fetch all master skills
    master_skills = Skill.query.all()
    matched_skills = []
    
    for skill in master_skills:
        # Match using customized boundary regex to support symbols like C++, Vue.js
        escaped_name = re.escape(skill.name)
        if re.search(r'[^a-zA-Z0-9]$', skill.name):
            # Special case for C++, Node.js (non-word char at end)
            pattern = r'(?:\b|(?<=\s)|(?<=^))' + escaped_name + r'(?:\b|(?=\s)|(?=$)|(?=[,.;]))'
        else:
            pattern = r'\b' + escaped_name + r'\b'
            
        if re.search(pattern, text, re.IGNORECASE):
            matched_skills.append(skill)
            
            if persist_skills and user_id:
                # Check if user already has this skill
                existing = UserSkill.query.filter_by(user_id=user_id, skill_id=skill.id).first()
                if not existing:
                    user_skill = UserSkill(
                        user_id=user_id,
                        skill_id=skill.id,
                        proficiency='Intermediate',
                        source='parsed'
                    )
                    db.session.add(user_skill)
                
    if persist_skills and user_id:
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"Error saving parsed skills: {e}")
        
    return matched_skills

def analyze_resume(text, user_id, persist_skills=True):
    """
    Runs the AI Resume Analyzer Workflow.
    Uses Google Gemini API if GEMINI_API_KEY is configured, else falls back to robust local rule-based heuristics.
    Set persist_skills=False for temporary comparisons so user profile skills are not modified.
    """
    api_key = current_app.config.get('GEMINI_API_KEY')
    
    from app.models import User
    user = db.session.get(User, user_id)
    skills_list = [us.skill.name for us in user.skills] if user and user.skills else []
    skills_str = ", ".join(skills_list) if skills_list else "None selected yet (evaluate based on text details)"
    
    if api_key:
        # 1. Run full dynamic AI Analysis using Gemini
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={api_key}"
        headers = {'Content-Type': 'application/json'}
        
        prompt = f"""
        You are an expert ATS (Applicant Tracking System) Auditor and Senior Career Coach.
        Run a complete, meticulous evaluation of the following resume text.
        
        Candidate's Master Skills Profile (Selected Skills):
        {skills_str}
        
        Resume Text:
        ---
        {text}
        ---
        
        Output MUST be a single valid JSON object containing exactly these fields:
        1. "name": E.g. "John Doe" (Extracted candidate name)
        2. "email": E.g. "john.doe@example.com"
        3. "phone": E.g. "+1-123-456-7890"
        4. "linkedin": E.g. "linkedin.com/in/johndoe"
        5. "github": E.g. "github.com/johndoe"
        6. "portfolio": E.g. "johndoe.dev"
        7. "address": E.g. "San Francisco, CA"
        8. "degree": E.g. "B.Tech", "MCA", "MBA", "B.Com", "MBBS"
        9. "specialization": E.g. "Computer Science", "Finance"
        10. "experience_years": Estimated years of professional experience (Float)
        11. "predicted_job_role": Recommended career target role.
        12. "ats_score": Overall ATS compatibility score (0-100) based on how well the Resume Text matches the Candidate's Master Skills Profile and industry standards.
        13. "ats_compatibility": Meticulous paragraph analysis of ATS behavior.
        14. "sections_detected": List of detected sections (e.g. ["Education", "Skills", "Experience"])
        15. "missing_sections": List of standard sections missing from the resume.
        16. "formatting_issues": List of formatting issue descriptions (fonts, margins, casing).
        17. "keyword_readability": Analysis of keyword densities and scanning ease.
        18. "resume_score_breakdown": Object with keys "formatting", "experience", "skills", "education", "keywords", "projects" (each 0-100)
        19. "technical_skills": List of technical skills extracted.
        20. "soft_skills": List of soft skills extracted.
        21. "missing_skills": Comma-separated list of recommended target skills that are in the Candidate's Master Skills Profile but missing or underrepresented in the Resume Text, or industry-standard target skills that the candidate should add.
        22. "suggestions": List of actionable recommendations for stronger resume bullet points, highlighting how to weave in the Candidate's Master Skills Profile more effectively.
        23. "grammar_spell_checking": List of spelling, grammar, or punctuation errors found.
        24. "action_verb_analysis": Analysis of action verbs used with suggestions.
        25. "achievement_detection": Assessment of whether accomplishments are quantified with metrics.
        26. "experience_analysis": Object with keys "duration", "progression", "gaps", "relevance"
        27. "education_analysis": Object with keys "degree", "cgpa", "grad_year", "missing_info"
        28. "project_analysis": Object with keys "technologies", "github_links", "demo_links", "impact"
        29. "certification_analysis": List of detected certs and suggested ones.
        30. "portfolio_analysis": Object with keys "github", "linkedin", "portfolio_website"
        31. "career_recommendations": List of 3 suggested career path titles.
        32. "salary_prediction": Predicted range (e.g. "$75,000 - $90,000")
        33. "resume_grade": Rating from "A+", "A", "B+", "B", "C".
        34. "industry_readiness": Object with keys "software_dev", "ai_ml", "data_science", "cybersecurity", "cloud", "devops" (each 0-100)
        35. "cover_letter": A beautifully formatted professional cover letter matching their profile.
        36. "roadmap": A detailed bulleted learning roadmap to cover skill gaps.
        37. "linkedin_recommendations": Object with keys "trending_keywords" (List of strings), "missing_technical_skills" (List of strings), "profile_improvements" (List of strings)
        38. "career_mentor_recommendations": Object with keys "recommended_courses" (List of objects with keys "name", "provider", "duration"), "recommended_certifications" (List of strings), "career_paths" (List of strings), "learning_roadmap_highlights" (List of strings), "salary_insights" (A short paragraph explaining market trends for their role/skills)
        
        Ensure output is pure JSON. Do not write markdown tags like ```json.
        """
        
        payload = {
            "contents": [{
                "parts": [{"text": prompt}]
            }],
            "generationConfig": {
                "responseMimeType": "application/json"
            }
        }
        
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=20)
            if response.status_code == 200:
                result = response.json()
                content = result['candidates'][0]['content']['parts'][0]['text'].strip()
                analysis = json.loads(content)
                
                # Check for standard return keys or write them if missing
                analysis.setdefault('course_recommendations', analysis.get('roadmap', 'Study missing skills on freeCodeCamp / Coursera.'))
                return populate_flat_fields_for_compatibility(analysis, text, user_id, persist_skills=persist_skills)
        except Exception as e:
            print(f"Gemini resume analysis failed: {e}. Falling back to rule-based engine.")
            
    # 2. Rule-based Heuristics Fallback Engine
    return populate_flat_fields_for_compatibility(run_local_heuristics(text, user_id, persist_skills=persist_skills), text, user_id, skills_already_synced=True, persist_skills=persist_skills)

def populate_flat_fields_for_compatibility(analysis, text, user_id, skills_already_synced=False, persist_skills=True):
    """
    Ensures legacy database columns are correctly synced with JSON output.
    """
    # Sync skills to UserSkill database
    if not skills_already_synced and persist_skills:
        parse_skills_from_text(text, user_id, persist_skills=True)
    
    # Format sub-items to strings for flat columns
    projects_list = []
    pa = analysis.get('project_analysis', {})
    if isinstance(pa, dict):
        if pa.get('technologies'): projects_list.append(f"Tech: {pa['technologies']}")
        if pa.get('impact'): projects_list.append(f"Impact: {pa['impact']}")
    elif isinstance(pa, str):
        projects_list.append(pa)
        
    projects_str = "\n".join(projects_list) if projects_list else "Heuristically extracted projects."
    
    certs = analysis.get('certification_analysis', [])
    cert_str = ", ".join(certs) if isinstance(certs, list) else str(certs)
    
    analysis['degree'] = analysis.get('degree', 'B.Tech')
    analysis['specialization'] = analysis.get('specialization', 'General Engineering')
    analysis['projects'] = projects_str
    analysis['certifications'] = cert_str
    try:
        analysis['experience_years'] = float(str(analysis.get('experience_years') or 0.0).strip())
    except (TypeError, ValueError):
        analysis['experience_years'] = 0.0
    analysis['predicted_job_role'] = analysis.get('predicted_job_role', 'Associate Systems Engineer')
    try:
        raw_score = analysis.get('ats_score')
        if raw_score is None or raw_score == '':
            analysis['resume_score'] = 60
        else:
            analysis['resume_score'] = int(float(str(raw_score).replace('%', '').strip()))
    except (TypeError, ValueError):
        analysis['resume_score'] = 60
    
    # missing skills
    ms = analysis.get('missing_skills')
    if isinstance(ms, list):
        analysis['missing_skills'] = ", ".join(ms)
    
    # course recs
    cr = analysis.get('course_recommendations', '')
    if not cr:
        cr = analysis.get('roadmap', 'Learn missing skills on Coursera / Udemy.')
    analysis['course_recommendations'] = cr
    
    # LinkedIn & Career Mentor recommendations defaults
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
            'Learn containerization basics with Docker and Deploy to Cloud'
        ],
        'salary_insights': 'Professionals with these skills typically earn between $70,000 and $95,000 annually. Adding cloud certifications or containerization skills can increase this range by 15-20%.'
    })
    
    return analysis

def run_local_heuristics(text, user_id, persist_skills=True):
    """
    Runs fully local rule-based regex parsing and heuristics.
    Provides complete structured dict compatible with all 32 specifications.
    """
    if not text:
        text = "Sample Resume Text"
        
    # Extract Personal Info
    email_match = re.search(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', text)
    email = email_match.group(0) if email_match else "contact@example.com"
    
    phone_match = re.search(r'\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b', text)
    phone = phone_match.group(0) if phone_match else "Not provided"
    
    linkedin_match = re.search(r'\b(?:https?://)?(?:www\.)?linkedin\.com/in/[a-zA-Z0-9_-]+\b', text, re.I)
    linkedin = linkedin_match.group(0) if linkedin_match else "Not provided"
    
    github_match = re.search(r'\b(?:https?://)?(?:www\.)?github\.com/[a-zA-Z0-9_-]+\b', text, re.I)
    github = github_match.group(0) if github_match else "Not provided"
    
    portfolio_match = re.search(r'\b(?:https?://)?(?:www\.)?(?:[a-zA-Z0-9_-]+\.github\.io|[a-zA-Z0-9_-]+\.dev|behance\.net/[a-zA-Z0-9_-]+|dribbble\.com/[a-zA-Z0-9_-]+)\b', text, re.I)
    portfolio = portfolio_match.group(0) if portfolio_match else "Not provided"
    
    # Extract Name (Heuristically: first non-empty line of text, if not too long and no symbols)
    lines = [l.strip() for l in text.split('\n') if l.strip()]
    name = "Candidate Name"
    for l in lines[:5]:
        if 3 < len(l) < 35 and not re.search(r'[^a-zA-Z\s.]', l) and l.lower() not in ['resume', 'curriculum vitae', 'cv', 'profile', 'contact']:
            name = l
            break
            
    # Simple address extraction
    address = "Not detected"
    for l in lines[:15]:
        if re.search(r'\b(?:street|road|avenue|city|state|zip|pin|india|usa|london|new york|california)\b', l, re.I):
            address = l
            break

    # Degree & Specialization
    degree = "B.Tech"
    if re.search(r'\b(?:mca|bca|master of computer applications|bachelor of computer applications)\b', text, re.IGNORECASE):
        degree = "MCA"
    elif re.search(r'\b(?:mba|bba|master of business administration|bachelor of business administration)\b', text, re.IGNORECASE):
        degree = "MBA"
    elif re.search(r'\b(?:b\.?com|m\.?com|bachelor of commerce|master of commerce|chartered accountant)\b', text, re.IGNORECASE):
        degree = "B.Com"
    elif re.search(r'\b(?:mbbs|md|nursing|pharmacy)\b', text, re.IGNORECASE):
        degree = "MBBS"
        
    specialization = "Computer Science"
    if degree == "MBA":
        specialization = "Finance" if re.search(r'\b(?:finance|banking|investment)\b', text, re.I) else "Marketing"
    elif degree == "B.Com":
        specialization = "Taxation" if re.search(r'\b(?:tax|gst|audit)\b', text, re.I) else "Accountancy"
    elif degree == "MBBS":
        specialization = "Nursing" if re.search(r'\bnurse\b', text, re.I) else "General Medicine"

    # Extract database skills
    matched_skills = parse_skills_from_text(text, user_id, persist_skills=persist_skills)
    skills_list = [s.name for s in matched_skills]
    
    # Differentiate Tech vs Soft (seed uses 'Soft Skills', legacy rows may use 'Soft Skill')
    tech_skills = [s.name for s in matched_skills if s.category not in ['Soft Skill', 'Soft Skills', 'Aptitude Topic', 'Aptitude']]
    soft_skills = [s.name for s in matched_skills if s.category in ['Soft Skill', 'Soft Skills']]
    if not soft_skills:
        # Fallback soft skills detection
        commons = ['communication', 'leadership', 'problem solving', 'teamwork', 'time management', 'adaptability', 'creativity']
        for c in commons:
            if re.search(r'\b' + c + r'\b', text, re.I):
                soft_skills.append(c.capitalize())
                
    if not soft_skills:
        soft_skills = ["Communication", "Problem Solving"]
        
    # Estimate Experience
    experience_years = 0.0
    exp_match = re.search(r'\b(\d+(?:\.\d+)?)\+?\s*years?\b(?:\s*of)?\s*experience', text, re.I)
    if exp_match:
        experience_years = float(exp_match.group(1))
    else:
        intervals = re.findall(r'\b(20\d{2})\s*(?:-|to)\s*(Present|20\d{2})\b', text, re.I)
        total_months = 0
        from datetime import date
        current_year = date.today().year
        for start, end in intervals:
            start_yr = int(start)
            end_yr = current_year if end.lower() == 'present' else int(end)
            diff = max(0, end_yr - start_yr)
            total_months += diff * 12
        if total_months > 0:
            experience_years = round(total_months / 12, 1)

    predicted_job_role = "Software Engineer"
    if degree == "MBA":
        predicted_job_role = "Business Analyst"
    elif degree == "B.Com":
        predicted_job_role = "Financial Accountant"
    elif degree == "MBBS":
        predicted_job_role = "Medical Consultant"

    # Section Recognition
    sections_checked = {
        "Professional Summary": r'\b(?:summary|profile|objective|summary of qualifications)\b',
        "Skills": r'\b(?:skills|technical skills|competencies|expertise)\b',
        "Experience": r'\b(?:experience|work experience|employment|history|professional career)\b',
        "Projects": r'\b(?:projects|academic projects|key projects|major projects)\b',
        "Education": r'\b(?:education|academic details|study|qualifications)\b',
        "Certifications": r'\b(?:certifications|credentials|licenses|courses)\b',
        "Achievements": r'\b(?:achievements|accomplishments|awards|honors)\b',
        "Languages": r'\b(?:languages|linguistic)\b',
        "Interests": r'\b(?:interests|hobbies|extracurriculars)\b'
    }
    
    sections_detected = []
    missing_sections = []
    for sec_name, pattern in sections_checked.items():
        if re.search(pattern, text, re.IGNORECASE):
            sections_detected.append(sec_name)
        else:
            missing_sections.append(sec_name)

    # Formatting Analysis
    formatting_issues = []
    if len(text.split('\n')) > 300:
        formatting_issues.append("Resume exceeds ideal page constraints (too wordy).")
    if not re.search(r'[•\-*▪]', text):
        formatting_issues.append("Missing standard bullet points structure.")
    if len(formatting_issues) == 0:
        formatting_issues.append("Good consistency and visual structure.")

    # Spelling & Grammar Simulation
    grammar_spell_checking = []
    # Heuristically check double spaces
    if "  " in text:
        grammar_spell_checking.append("Double spaces detected in text body.")
    # Check space before punctuation
    if re.search(r'\s+[,.;?]', text):
        grammar_spell_checking.append("Spacing errors before punctuation marks (e.g. 'word ,').")
    # Check lowercase starting sentences
    if re.search(r'\.\s+[a-z]', text):
        grammar_spell_checking.append("Capitalization errors at the start of sentences.")
    if not grammar_spell_checking:
        grammar_spell_checking.append("No critical grammatical errors detected.")

    # Action Verb Analysis
    action_verbs = ['developed', 'implemented', 'designed', 'led', 'optimized', 'engineered', 'created', 'managed', 'formulated']
    verbs_found = [v.capitalize() for v in action_verbs if re.search(r'\b' + v + r'\b', text, re.I)]
    verbs_suggested = [v.capitalize() for v in action_verbs if v.capitalize() not in verbs_found]

    # Achievement Detection
    achievement_metrics = re.findall(r'\b(?:\d+%\s*(?:increase|reduction|growth|improvement)|saved\s*\$\d+|\d+\s*clients|led\s*a\s*team\s*of\s*\d+)\b', text, re.I)
    achievement_detected = True if achievement_metrics else False
    achievement_analysis = [f"Quantified achievement metrics found: {', '.join(achievement_metrics)}"] if achievement_detected else ["Add numbers, percentages (%), and dollars ($) to your bullets to show measurable impact."]

    # Salary Prediction Heuristic
    base_sal = 60000
    if degree in ['MBA', 'MCA']: base_sal += 15000
    base_sal += int(experience_years * 8000)
    salary_prediction = f"${base_sal:,} - ${base_sal + 20000:,}"

    # Industry Readiness
    soft_dev_score = min(100, 30 + len([s for s in tech_skills if s in ['Python', 'JavaScript', 'SQL', 'Git', 'Docker', 'HTML5', 'CSS3']]) * 12)
    ai_ml_score = min(100, 20 + len([s for s in tech_skills if s in ['Python', 'MATLAB', 'SQL']]) * 20)
    data_science_score = min(100, 20 + len([s for s in tech_skills if s in ['Python', 'SQL', 'Excel']]) * 20)
    cyber_score = min(100, 10 + len([s for s in tech_skills if s in ['Linux', 'SQL', 'Python']]) * 15)
    cloud_score = min(100, 15 + len([s for s in tech_skills if s in ['Docker', 'Kubernetes', 'AWS']]) * 25)
    devops_score = min(100, 15 + len([s for s in tech_skills if s in ['Docker', 'Git', 'Kubernetes', 'Jenkins']]) * 20)
    
    industry_readiness = {
        "software_dev": soft_dev_score,
        "ai_ml": ai_ml_score,
        "data_science": data_science_score,
        "cybersecurity": cyber_score,
        "cloud": cloud_score,
        "devops": devops_score
    }

    # Resume Grade
    score = 40
    if degree: score += 15
    if experience_years > 0: score += 15
    if len(tech_skills) >= 4: score += 15
    if achievement_detected: score += 15
    score = min(100, score)
    
    resume_grade = "C"
    if score >= 90: resume_grade = "A+"
    elif score >= 80: resume_grade = "A"
    elif score >= 70: resume_grade = "B+"
    elif score >= 60: resume_grade = "B"

    # Missing Skills Gap Comparison
    target_benchmarks = ['Git', 'SQL', 'Docker', 'Python', 'Communication', 'Problem Solving']
    missing_skills = [s for s in target_benchmarks if s not in skills_list]
    missing_skills_str = ", ".join(missing_skills) if missing_skills else "No major skill gaps identified!"

    # Suggested learning course recommendations
    course_recs = []
    for s in missing_skills:
        course_recs.append(f"Learn {s} Fundamentals - freeCodeCamp {s} course")
    if not course_recs:
        course_recs = ["All core degree skills present! Explore advanced certifications."]
    course_recs_str = "\n".join(course_recs)

    # Static template generation for Cover Letter and Roadmap
    cover_letter = f"""Dear Hiring Team,

I am writing to express my strong interest in a career as a {predicted_job_role}. Having completed my studies in {degree} ({specialization}) and accumulated {experience_years} years of hands-on experience, I am confident in my ability to add significant value to your engineering organization.

Throughout my career, I have refined my skills in: {', '.join(tech_skills[:4])}. Additionally, my proficiency in {', '.join(soft_skills[:2])} has allowed me to collaborate effectively in diverse team structures.

I look forward to discussing how my experience and passion align with your needs.

Sincerely,
{name}"""

    roadmap = f"""### AI Career Roadmap for {name}
* **Goal**: Transition to {predicted_job_role}
* **Next 30 Days**: 
  - Study and close core gaps: {missing_skills_str}
  - Build two portfolio projects highlighting your engineering focus.
* **Next 60 Days**:
  - Focus on coding challenges on LeetCode / HackerRank.
  - Complete certifications like AWS Certified Cloud Practitioner.
* **Next 90 Days**:
  - Update LinkedIn profiles and begin active outreach to recruiters.
  - Take mock interviews with Mr.Coach."""

    # Suggestions list
    suggestions = [
        "Include more numbers and metrics to substantiate project outcomes.",
        "Ensure consistent indentation and page padding constraints.",
        f"Add the following missing industry keywords: {missing_skills_str}."
    ]

    analysis = {
        'name': name,
        'email': email,
        'phone': phone,
        'linkedin': linkedin,
        'github': github,
        'portfolio': portfolio,
        'address': address,
        'degree': degree,
        'specialization': specialization,
        'experience_years': experience_years,
        'predicted_job_role': predicted_job_role,
        'ats_score': score,
        'ats_compatibility': "The resume layout has decent parsing consistency but lacks enough industry-specific keywords and quantified bullet points. Adding metrics and completing skill gaps will boost performance.",
        'sections_detected': sections_detected,
        'missing_sections': missing_sections,
        'formatting_issues': formatting_issues,
        'keyword_readability': "Average. Section headers are easily scanned by standard systems, but keyword density can be improved.",
        'resume_score_breakdown': {
            'formatting': 80,
            'experience': int(min(100, 30 + experience_years * 14)),
            'skills': int(min(100, 40 + len(skills_list) * 8)),
            'education': 90 if degree else 50,
            'keywords': int(min(100, 35 + len(tech_skills) * 10)),
            'projects': 70
        },
        'technical_skills': tech_skills,
        'soft_skills': soft_skills,
        'missing_skills': missing_skills,
        'suggestions': suggestions,
        'grammar_spell_checking': grammar_spell_checking,
        'action_verb_analysis': f"You used action verbs like: {', '.join(verbs_found[:3])}. Consider adding: {', '.join(verbs_suggested[:3])}.",
        'achievement_detection': achievement_analysis[0],
        'experience_analysis': {
            'duration': f"{experience_years} years estimated.",
            'progression': "Steady",
            'gaps': "No significant employment gaps identified.",
            'relevance': "Relevant to engineering and analysis roles."
        },
        'education_analysis': {
            'degree': degree,
            'cgpa': "Not specified (Consider adding GPA if >3.0/4.0).",
            'grad_year': "Estimated recent graduate",
            'missing_info': "GPA or graduation year might be omitted."
        },
        'project_analysis': {
            'technologies': ", ".join(tech_skills[:3]),
            'github_links': github,
            'demo_links': portfolio,
            'impact': "Moderate. Projects demonstrate implementation skills but lack scaled impact."
        },
        'certification_analysis': ["AWS Certified Practitioner (Recommended)", "Scrum Master (Recommended)"],
        'portfolio_analysis': {
            'github': "Detected" if github != "Not provided" else "Missing",
            'linkedin': "Detected" if linkedin != "Not provided" else "Missing",
            'portfolio_website': "Detected" if portfolio != "Not provided" else "Missing"
        },
        'career_recommendations': [predicted_job_role, f"Associate {predicted_job_role}", "Technology Analyst"],
        'salary_prediction': salary_prediction,
        'resume_ranking': resume_grade,
        'industry_readiness': industry_readiness,
        'cover_letter': cover_letter,
        'roadmap': roadmap,
        'projects_str': "Standard parsed projects structure",
        'certifications_str': "Standard parsed certifications structure",
        'course_recommendations': course_recs_str
    }
    
    # Save the database flat fields
    analysis['projects'] = "Parsed projects list."
    analysis['certifications'] = "Parsed certifications."
    
    return analysis
