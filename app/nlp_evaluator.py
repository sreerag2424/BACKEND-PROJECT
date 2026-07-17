import re
import math
from collections import Counter

# Try importing sentence-transformers for advanced semantic similarity
TRANSFORMERS_AVAILABLE = False
nlp_model = None

try:
    from sentence_transformers import SentenceTransformer, util
    # Load a lightweight model
    nlp_model = SentenceTransformer('all-MiniLM-L6-v2')
    TRANSFORMERS_AVAILABLE = True
    print("NLP: sentence-transformers model loaded successfully.")
except Exception as e:
    print(f"NLP: sentence-transformers not available or failed to load: {e}. Using robust token-based fallback.")

# Try importing spacy for helper functions like tokenization & lemmatization
SPACY_AVAILABLE = False
spacy_nlp = None
try:
    import spacy
    # Try loading small English model
    spacy_nlp = spacy.load('en_core_web_sm')
    SPACY_AVAILABLE = True
    print("NLP: spaCy model loaded successfully.")
except Exception as e:
    print(f"NLP: spaCy not available or failed to load: {e}. Using pure Python string operations.")

# Standard stop words list for cleaning text in pure Python fallback
STOP_WORDS = set([
    'a', 'about', 'above', 'after', 'again', 'against', 'all', 'am', 'an', 'and', 'any', 'are', 'arent', 'as', 'at',
    'be', 'because', 'been', 'before', 'being', 'below', 'between', 'both', 'but', 'by', 'cant', 'cannot', 'could',
    'did', 'didnt', 'do', 'does', 'doesnt', 'doing', 'dont', 'down', 'during', 'each', 'few', 'for', 'from', 'further',
    'had', 'hadnt', 'has', 'hasnt', 'have', 'havent', 'having', 'he', 'hed', 'hell', 'hes', 'her', 'here', 'heres',
    'hers', 'herself', 'him', 'himself', 'his', 'how', 'hows', 'i', 'id', 'ill', 'im', 'ive', 'if', 'in', 'into', 'is',
    'isnt', 'it', 'its', 'itself', 'lets', 'me', 'more', 'most', 'mustnt', 'my', 'myself', 'no', 'nor', 'not', 'of',
    'off', 'on', 'once', 'only', 'or', 'other', 'ought', 'our', 'ours', 'ourselves', 'out', 'over', 'own', 'same',
    'shant', 'she', 'shed', 'shell', 'shes', 'should', 'shouldnt', 'so', 'some', 'such', 'than', 'that', 'thats',
    'the', 'their', 'theirs', 'them', 'themselves', 'then', 'there', 'theres', 'these', 'they', 'theyd', 'theyll',
    'theyre', 'theyve', 'this', 'those', 'through', 'to', 'too', 'under', 'until', 'up', 'very', 'was', 'wasnt',
    'we', 'wed', 'well', 'were', 'weve', 'werent', 'what', 'whats', 'when', 'whens', 'where', 'wheres', 'which',
    'while', 'who', 'whos', 'whom', 'why', 'whys', 'with', 'wont', 'would', 'wouldnt', 'you', 'youd', 'youll',
    'youre', 'youve', 'your', 'yours', 'yourself', 'yourselves'
])

def clean_and_tokenize(text):
    """
    Cleans text by removing punctuation, lowercasing, and splitting into words.
    Uses spaCy if available, else pure Python regex.
    """
    if not text:
        return []
    
    if SPACY_AVAILABLE and spacy_nlp:
        doc = spacy_nlp(text.lower())
        tokens = [token.lemma_ for token in doc if not token.is_stop and not token.is_punct and token.text.strip()]
        return tokens
    else:
        text = text.lower()
        # Remove punctuation
        text = re.sub(r'[^\w\s]', '', text)
        words = text.split()
        # Filter stop words
        tokens = [w for w in words if w not in STOP_WORDS and w.strip()]
        return tokens

def compute_cosine_similarity(vec1, vec2):
    """
    Calculates cosine similarity between two frequency dictionaries.
    """
    intersection = set(vec1.keys()) & set(vec2.keys())
    numerator = sum([vec1[x] * vec2[x] for x in intersection])
    
    sum1 = sum([vec1[x]**2 for x in vec1.keys()])
    sum2 = sum([vec2[x]**2 for x in vec2.keys()])
    
    denominator = math.sqrt(sum1) * math.sqrt(sum2)
    
    if not denominator:
        return 0.0
    else:
        return float(numerator) / denominator

def evaluate_answer(candidate_answer, model_answer, keywords_str):
    """
    Evaluates candidate's answer against model answer and keywords.
    Returns (score, feedback_text).
    """
    global TRANSFORMERS_AVAILABLE
    if not candidate_answer or not candidate_answer.strip():
        return 0.0, "No response provided. Please attempt the question."
        
    # Clean the input texts
    candidate_tokens = clean_and_tokenize(candidate_answer)
    model_tokens = clean_and_tokenize(model_answer)
    
    # 1. Keywords Match Analysis
    keywords = [k.strip().lower() for k in keywords_str.split(',')] if keywords_str else []
    found_keywords = []
    missing_keywords = []
    
    candidate_answer_lower = candidate_answer.lower()
    for kw in keywords:
        # Check for word boundary matching
        pattern = r'\b' + re.escape(kw) + r'\b'
        if re.search(pattern, candidate_answer_lower):
            found_keywords.append(kw)
        else:
            missing_keywords.append(kw)
            
    keyword_score = (len(found_keywords) / len(keywords) * 100.0) if keywords else 100.0
    
    # 2. Semantic Similarity Score
    semantic_score = 0.0
    
    if TRANSFORMERS_AVAILABLE and nlp_model:
        try:
            # Encode sentences to get their embeddings
            emb1 = nlp_model.encode(candidate_answer, convert_to_tensor=True)
            emb2 = nlp_model.encode(model_answer, convert_to_tensor=True)
            
            # Compute cosine similarity
            similarity_tensor = util.cos_sim(emb1, emb2)
            similarity = float(similarity_tensor.item())
            
            # Normalize to 0-100 range
            semantic_score = max(0.0, min(100.0, similarity * 100.0))
        except Exception as e:
            print(f"Error computing transformers similarity: {e}. Falling back to token similarity.")
            TRANSFORMERS_AVAILABLE = False
            
    if not TRANSFORMERS_AVAILABLE:
        # Fallback to Jaccard / Cosine TF Vector Similarity
        vec1 = Counter(candidate_tokens)
        vec2 = Counter(model_tokens)
        
        cosine_sim = compute_cosine_similarity(vec1, vec2)
        # Scale to 0-100 and add a little boost for longer explanations that hit keywords
        semantic_score = min(100.0, cosine_sim * 100.0 + (len(found_keywords) * 2.0))

    # 3. Overall Weighted Score (40% Keywords + 60% Semantic Similarity)
    overall_score = (0.4 * keyword_score) + (0.6 * semantic_score)
    overall_score = round(max(0.0, min(100.0, overall_score)), 1)
    
    # 4. Generate Structured Feedback
    feedback = ""
    if overall_score >= 85:
        feedback = "Excellent answer! You covered all the core concepts and aligned well with standard technical explanations."
    elif overall_score >= 60:
        feedback = "Good response. You explained the main concepts well."
        if missing_keywords:
            feedback += f" To improve, try expanding on: {', '.join(missing_keywords)}."
    elif overall_score >= 35:
        feedback = "Fair attempt, but your response lacks key technical depth."
        if missing_keywords:
            feedback += f" You should focus on addressing these essential points: {', '.join(missing_keywords)}."
        feedback += " Review the model answer to understand the structure better."
    else:
        feedback = "Needs improvement. Your response did not address the core concepts."
        if missing_keywords:
            feedback += f" Try incorporating these concepts: {', '.join(missing_keywords)}."
        feedback += " Review the model answer and practice again."
        
    return overall_score, feedback
