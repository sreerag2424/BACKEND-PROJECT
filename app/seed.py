from app.models import db, Skill, InterviewQuestion, User

def seed_data():
    # 1. Create Default Users (if they don't exist)
    admin_user = User.query.filter_by(email='admin@interviewcoach.com').first()
    if not admin_user:
        admin = User(username='admin', email='admin@interviewcoach.com', role='admin')
        admin.set_password('adminpassword')
        db.session.add(admin)
        print("Admin user seeded.")
        
    candidate_user = User.query.filter_by(email='candidate@interviewcoach.com').first()
    if not candidate_user:
        candidate = User(username='candidate', email='candidate@interviewcoach.com', role='candidate')
        candidate.set_password('candidatepassword')
        db.session.add(candidate)
        print("Demo candidate user seeded.")

    # 2. Seed Skills (insert missing standard skills dynamically)
    skills_to_seed = [
        # Programming Languages (20)
        ('Java', 'Programming'), ('Python', 'Programming'), ('JavaScript', 'Programming'), ('TypeScript', 'Programming'),
        ('C', 'Programming'), ('C++', 'Programming'), ('C#', 'Programming'), ('PHP', 'Programming'),
        ('Go', 'Programming'), ('Rust', 'Programming'), ('Kotlin', 'Programming'), ('Swift', 'Programming'),
        ('Dart', 'Programming'), ('R', 'Programming'), ('SQL', 'Programming'), ('Scala', 'Programming'),
        ('Perl', 'Programming'), ('Julia', 'Programming'), ('Haskell', 'Programming'), ('Ruby', 'Programming'),
        
        # Frontend Development (20)
        ('HTML5', 'Frontend'), ('CSS3', 'Frontend'), ('Bootstrap', 'Frontend'), ('Tailwind CSS', 'Frontend'),
        ('React.js', 'Frontend'), ('Next.js', 'Frontend'), ('Angular', 'Frontend'), ('Vue.js', 'Frontend'),
        ('Svelte', 'Frontend'), ('Redux', 'Frontend'), ('jQuery', 'Frontend'), ('Material UI', 'Frontend'),
        ('Webpack', 'Frontend'), ('Babel', 'Frontend'), ('Sass', 'Frontend'), ('Less', 'Frontend'),
        ('Web Components', 'Frontend'), ('NPM', 'Frontend'), ('Yarn', 'Frontend'), ('Vite', 'Frontend'),
        
        # Backend Development (20)
        ('Node.js', 'Backend'), ('Express.js', 'Backend'), ('Django', 'Backend'), ('Flask', 'Backend'),
        ('Spring Boot', 'Backend'), ('Laravel', 'Backend'), ('ASP.NET', 'Backend'), ('FastAPI', 'Backend'),
        ('NestJS', 'Backend'), ('REST API', 'Backend'), ('GraphQL', 'Backend'), ('Microservices', 'Backend'),
        ('Koa', 'Backend'), ('Hapi', 'Backend'), ('Gin', 'Backend'), ('Rails', 'Backend'),
        ('Phoenix', 'Backend'), ('Actix', 'Backend'), ('WebSockets', 'Backend'), ('gRPC', 'Backend'),
        
        # Mobile Development (10)
        ('Flutter', 'Mobile'), ('React Native', 'Mobile'), ('Android Development', 'Mobile'), ('iOS Development', 'Mobile'),
        ('Xamarin', 'Mobile'), ('Ionic', 'Mobile'), ('SwiftUI', 'Mobile'), ('Objective-C', 'Mobile'),
        ('Kotlin Multiplatform', 'Mobile'), ('PhoneGap', 'Mobile'),
        
        # Database (15)
        ('MySQL', 'Database'), ('PostgreSQL', 'Database'), ('MongoDB', 'Database'), ('SQLite', 'Database'),
        ('Firebase', 'Database'), ('Redis', 'Database'), ('Oracle', 'Database'), ('SQL Server', 'Database'),
        ('MariaDB', 'Database'), ('Cassandra', 'Database'), ('DynamoDB', 'Database'), ('CouchDB', 'Database'),
        ('Neo4j', 'Database'), ('InfluxDB', 'Database'), ('H2 Database', 'Database'),
        
        # AI / Machine Learning (25)
        ('Artificial Intelligence', 'AI'), ('Machine Learning', 'AI'), ('Deep Learning', 'AI'), ('Neural Networks', 'AI'),
        ('Computer Vision', 'AI'), ('Natural Language Processing', 'AI'), ('Generative AI', 'AI'), ('Prompt Engineering', 'AI'),
        ('LLMs', 'AI'), ('LangChain', 'AI'), ('RAG', 'AI'), ('TensorFlow', 'AI'), ('PyTorch', 'AI'),
        ('Scikit-learn', 'AI'), ('OpenCV', 'AI'), ('Pandas', 'AI'), ('NumPy', 'AI'), ('Matplotlib', 'AI'),
        ('Data Analysis', 'AI'), ('Data Visualization', 'AI'), ('MLOps', 'AI'), ('Keras', 'AI'),
        ('Hugging Face', 'AI'), ('NLTK', 'AI'), ('XGBoost', 'AI'),
        
        # Cloud Computing (12)
        ('AWS', 'Cloud'), ('Microsoft Azure', 'Cloud'), ('Google Cloud Platform', 'Cloud'), ('DigitalOcean', 'Cloud'),
        ('Heroku', 'Cloud'), ('Firebase Hosting', 'Cloud'), ('Cloud Computing', 'Cloud'), ('Cloudflare', 'Cloud'),
        ('Azure DevOps', 'Cloud'), ('AWS Lambda', 'Cloud'), ('Serverless Framework', 'Cloud'), ('OpenStack', 'Cloud'),
        
        # DevOps (20)
        ('Git', 'DevOps'), ('GitHub', 'DevOps'), ('GitLab', 'DevOps'), ('Docker', 'DevOps'),
        ('Kubernetes', 'DevOps'), ('Jenkins', 'DevOps'), ('CI/CD', 'DevOps'), ('Linux', 'DevOps'),
        ('Bash', 'DevOps'), ('Shell Scripting', 'DevOps'), ('Terraform', 'DevOps'), ('Nginx', 'DevOps'),
        ('Ansible', 'DevOps'), ('Puppet', 'DevOps'), ('Chef', 'DevOps'), ('Prometheus', 'DevOps'),
        ('Grafana', 'DevOps'), ('ELK Stack', 'DevOps'), ('Splunk', 'DevOps'), ('Vagrant', 'DevOps'),
        
        # Cybersecurity (15)
        ('Ethical Hacking', 'Cybersecurity'), ('Penetration Testing', 'Cybersecurity'), ('Network Security', 'Cybersecurity'), ('Cryptography', 'Cybersecurity'),
        ('Kali Linux', 'Cybersecurity'), ('OWASP', 'Cybersecurity'), ('Burp Suite', 'Cybersecurity'), ('Wireshark', 'Cybersecurity'),
        ('Vulnerability Assessment', 'Cybersecurity'), ('Identity Access Management', 'Cybersecurity'), ('Incident Response', 'Cybersecurity'), ('Firewall', 'Cybersecurity'),
        ('VPN', 'Cybersecurity'), ('Security Auditing', 'Cybersecurity'), ('Threat Intelligence', 'Cybersecurity'),
        
        # Networking (15)
        ('TCP/IP', 'Networking'), ('DNS', 'Networking'), ('DHCP', 'Networking'), ('Routing', 'Networking'),
        ('Switching', 'Networking'), ('HTTP', 'Networking'), ('HTTPS', 'Networking'), ('Cisco Networking', 'Networking'),
        ('SSH', 'Networking'), ('FTP', 'Networking'), ('SFTP', 'Networking'), ('SMTP', 'Networking'),
        ('IMAP', 'Networking'), ('Active Directory', 'Networking'), ('Load Balancing', 'Networking'),
        
        # Data Science (10)
        ('Power BI', 'Data Science'), ('Tableau', 'Data Science'), ('Excel', 'Data Science'), ('Statistics', 'Data Science'),
        ('Business Intelligence', 'Data Science'), ('Data Mining', 'Data Science'), ('Predictive Analytics', 'Data Science'), ('SAS', 'Data Science'),
        ('PySpark', 'Data Science'), ('Big Data', 'Data Science'),
        
        # Testing (10)
        ('Manual Testing', 'Testing'), ('Automation Testing', 'Testing'), ('Selenium', 'Testing'), ('JUnit', 'Testing'),
        ('Postman', 'Testing'), ('Cypress', 'Testing'), ('API Testing', 'Testing'), ('Performance Testing', 'Testing'),
        ('LoadRunner', 'Testing'), ('JMeter', 'Testing'),
        
        # UI / UX Design (12)
        ('Figma', 'Design'), ('Adobe XD', 'Design'), ('Canva', 'Design'), ('Photoshop', 'Design'),
        ('Illustrator', 'Design'), ('UI Design', 'Design'), ('UX Design', 'Design'), ('Wireframing', 'Design'),
        ('Prototyping', 'Design'), ('User Research', 'Design'), ('Figma Design System', 'Design'), ('Interaction Design', 'Design'),
        
        # Project Management (10)
        ('Agile', 'Management'), ('Scrum', 'Management'), ('Kanban', 'Management'), ('Project Management', 'Management'),
        ('Product Management', 'Management'), ('Business Analysis', 'Management'), ('Jira', 'Management'), ('Trello', 'Management'),
        ('Asana', 'Management'), ('Product Roadmap', 'Management'),
        
        # Soft Skills (20)
        ('Communication', 'Soft Skills'), ('Leadership', 'Soft Skills'), ('Teamwork', 'Soft Skills'), ('Problem Solving', 'Soft Skills'),
        ('Critical Thinking', 'Soft Skills'), ('Decision Making', 'Soft Skills'), ('Adaptability', 'Soft Skills'), ('Time Management', 'Soft Skills'),
        ('Presentation Skills', 'Soft Skills'), ('Creativity', 'Soft Skills'), ('Negotiation', 'Soft Skills'), ('Public Speaking', 'Soft Skills'),
        ('Analytical Thinking', 'Soft Skills'), ('Attention to Detail', 'Soft Skills'), ('Collaboration', 'Soft Skills'), ('Customer Service', 'Soft Skills'),
        ('Emotional Intelligence', 'Soft Skills'), ('Conflict Resolution', 'Soft Skills'), ('Active Listening', 'Soft Skills'), ('Resilience', 'Soft Skills'),
        
        # Aptitude (10)
        ('Quantitative Aptitude', 'Aptitude'), ('Logical Reasoning', 'Aptitude'), ('Verbal Ability', 'Aptitude'), ('Data Interpretation', 'Aptitude'),
        ('Analytical Reasoning', 'Aptitude'), ('Non-Verbal Reasoning', 'Aptitude'), ('Puzzles', 'Aptitude'), ('Critical Reasoning', 'Aptitude'),
        ('Mathematical Reasoning', 'Aptitude'), ('Problem Solving Aptitude', 'Aptitude')
    ]
    
    existing_skills = {s.name.lower(): s for s in Skill.query.all()}
    added_count = 0
    for name, category in skills_to_seed:
        if name.lower() not in existing_skills:
            db.session.add(Skill(name=name, category=category))
            added_count += 1
        else:
            existing_skill = existing_skills[name.lower()]
            existing_skill.category = category
            
    if added_count > 0:
        db.session.commit()
        print(f"Standardized skills database updated: Added {added_count} new skills.")

    # 3. Seed Interview Questions (if table is empty or has fewer than 90 questions)
    # We want exactly 10 questions each for: Python, Web Dev, SQL, Engineering, Business, Accounting, Clinical, Aptitude, Behavioral
    if InterviewQuestion.query.count() < 90:
        # Clear existing questions to avoid conflicts and re-seed cleanly
        InterviewQuestion.query.delete()
        
        questions_to_seed = []
        
        # ==========================================
        # PYTHON STREAM (10 Questions)
        # ==========================================
        questions_to_seed.extend([
            {
                'text': 'What is the difference between a list and a tuple in Python?',
                'category': 'Python', 'difficulty': 'Easy',
                'model_answer': 'Lists are mutable, meaning their elements can be modified, added, or removed after creation, and they are defined using square brackets []. Tuples are immutable, meaning their elements cannot be changed once defined, and they are defined using parentheses (). Tuples are generally faster and consume less memory than lists.',
                'keywords': 'mutable,immutable,parenthesis,brackets,memory,performance'
            },
            {
                'text': 'Explain Python decorators and how they are used.',
                'category': 'Python', 'difficulty': 'Medium',
                'model_answer': 'Decorators in Python are functions that modify the behavior of another function without changing its source code. They wrap another function using the @decorator_name syntax. They are commonly used for logging, authorization, caching, and timing function executions.',
                'keywords': 'decorator,wrap,function,modify,syntax,wrapper,logging'
            },
            {
                'text': 'What is the Global Interpreter Lock (GIL) in Python and how does it affect multi-threading?',
                'category': 'Python', 'difficulty': 'Hard',
                'model_answer': 'The Global Interpreter Lock (GIL) is a mutex that protects access to Python objects, preventing multiple threads from executing Python bytecodes at once in CPython. This means multi-threading in Python cannot run CPU-bound code on multiple CPU cores in parallel. To run parallel CPU operations, developers use multi-processing instead.',
                'keywords': 'gil,lock,mutex,multithreading,parallel,cpu-bound,multiprocessing,cpython'
            },
            {
                'text': 'What are list comprehensions in Python and when should they be used instead of standard for-loops?',
                'category': 'Python', 'difficulty': 'Easy',
                'model_answer': 'List comprehensions provide a concise syntax to create lists in Python. They are written as [expression for item in iterable if condition]. They should be used for simple, readable mappings and filters, but avoided for complex logic to maintain code readability.',
                'keywords': 'comprehensions,concise,syntax,readable,iterable,loop'
            },
            {
                'text': 'Explain the difference between Generators and standard Iterables, and the purpose of the yield keyword.',
                'category': 'Python', 'difficulty': 'Medium',
                'model_answer': 'Standard iterables store all elements in memory, while Generators generate elements dynamically using lazy evaluation. The yield keyword converts a function into a generator, pausing execution and returning a value to the caller while saving state for the next call.',
                'keywords': 'generators,yield,lazy,memory,pause,state,next'
            },
            {
                'text': 'What is the purpose of *args and **kwargs in Python function definitions?',
                'category': 'Python', 'difficulty': 'Easy',
                'model_answer': '*args allows a function to accept any number of positional arguments as a tuple, while **kwargs allows it to accept any number of keyword arguments as a dictionary. They provide arguments flexibility in python functions.',
                'keywords': 'args,kwargs,arguments,positional,keyword,tuple,dictionary'
            },
            {
                'text': 'How does garbage collection work in Python?',
                'category': 'Python', 'difficulty': 'Hard',
                'model_answer': 'Python garbage collection primarily uses Reference Counting. When an object\'s references fall to zero, its memory is instantly freed. Additionally, it uses a cyclical garbage collector to detect and clean up reference cycles (objects referencing each other).',
                'keywords': 'garbage collection,reference counting,cycles,memory,freed,collector'
            },
            {
                'text': 'What is the difference between deep copy and shallow copy in Python?',
                'category': 'Python', 'difficulty': 'Medium',
                'model_answer': 'A shallow copy creates a new object but references the nested child objects of the original. A deep copy recursively copies all nested objects, creating a fully independent copy. Modifying nested items in a shallow copy affects the original.',
                'keywords': 'shallow,deep,copy,references,nested,independent,modify'
            },
            {
                'text': 'Explain Method Resolution Order (MRO) and the C3 Linearization algorithm in Python.',
                'category': 'Python', 'difficulty': 'Hard',
                'model_answer': 'Method Resolution Order (MRO) is the sequence in which classes are searched for a method during inheritance. Python uses the C3 Linearization algorithm to determine the order, which maintains local precedence and monotonicity in multiple inheritance.',
                'keywords': 'mro,inheritance,c3,linearization,order,search,classes'
            },
            {
                'text': 'What is the difference between __new__ and __init__ methods in Python class instantiation?',
                'category': 'Python', 'difficulty': 'Medium',
                'model_answer': '__new__ is the creator method that creates and returns a new object instance. __init__ is the initializer method that configures properties after the instance is created. __new__ is static, while __init__ takes the self parameter.',
                'keywords': 'new,init,create,initialize,instance,static,parameters'
            }
        ])
        
        # ==========================================
        # WEB DEV STREAM (10 Questions)
        # ==========================================
        questions_to_seed.extend([
            {
                'text': 'What is the DOM (Document Object Model) and how does standard vanilla JS interact with it?',
                'category': 'Web Dev', 'difficulty': 'Easy',
                'model_answer': 'The Document Object Model (DOM) is a programming interface for HTML and XML documents. It represents the page structure as a hierarchical tree of nodes. Vanilla JavaScript interacts with the DOM using APIs like document.getElementById, querySelector, addEventListener, and by modifying node attributes and innerHTML directly.',
                'keywords': 'dom,document,tree,nodes,querySelector,vanilla,elements'
            },
            {
                'text': 'Explain the difference between Client-Side Rendering (CSR) and Server-Side Rendering (SSR).',
                'category': 'Web Dev', 'difficulty': 'Medium',
                'model_answer': 'Client-Side Rendering (CSR) sends a blank HTML shell to the browser, and JavaScript downloads and renders the UI on the client side (common in React/Vue). Server-Side Rendering (SSR) compiles the HTML on the server and sends a fully populated page to the browser. SSR is better for SEO and initial load speed, while CSR provides faster page transitions.',
                'keywords': 'csr,ssr,server,client,rendering,seo,react,browser,load speed'
            },
            {
                'text': 'What are WebSockets and how do they differ from standard HTTP communication?',
                'category': 'Web Dev', 'difficulty': 'Hard',
                'model_answer': 'WebSockets provide a full-duplex, bi-directional persistent TCP connection between the client and the server, enabling real-time communications with minimal overhead. In contrast, HTTP is a stateless request-response protocol, requiring a new connection or polling for updates.',
                'keywords': 'websockets,http,bidirectional,persistent,real-time,duplex,connection'
            },
            {
                'text': 'Explain the CSS Box Model and how box-sizing affects it.',
                'category': 'Web Dev', 'difficulty': 'Easy',
                'model_answer': 'The CSS Box Model consists of content, padding, border, and margin. By default (content-box), width/height apply only to content. Changing box-sizing to border-box includes padding and border inside the set width/height, making layout math easier.',
                'keywords': 'box model,padding,border,margin,content-box,border-box,sizing'
            },
            {
                'text': 'What are RESTful APIs and which HTTP verbs are commonly used?',
                'category': 'Web Dev', 'difficulty': 'Easy',
                'model_answer': 'RESTful APIs use HTTP requests to access and manipulate resources. The standard verbs are GET (retrieve), POST (create), PUT (update entire resource), PATCH (partial update), and DELETE (remove resource), adhering to stateless constraints.',
                'keywords': 'rest,verbs,get,post,put,patch,delete,resource,stateless'
            },
            {
                'text': 'What is CORS (Cross-Origin Resource Sharing) and why do browsers enforce it?',
                'category': 'Web Dev', 'difficulty': 'Medium',
                'model_answer': 'CORS is a security mechanism enforced by browsers using HTTP headers to restrict resources on a web page from being requested from another domain than the origin. It prevents malicious scripts on one origin from accessing sensitive data on another.',
                'keywords': 'cors,browser,cross-origin,headers,origin,domain,security,block'
            },
            {
                'text': 'Compare LocalStorage, SessionStorage, and Cookies in client-side storage.',
                'category': 'Web Dev', 'difficulty': 'Medium',
                'model_answer': 'LocalStorage stores data with no expiration. SessionStorage clears data when the page session/tab ends. Cookies store small text strings sent with HTTP requests to the server, and they support set expiration times and security attributes like HttpOnly.',
                'keywords': 'localstorage,sessionstorage,cookies,expiration,tab,http requests,server,storage'
            },
            {
                'text': 'Explain the concept of Virtual DOM and reconciliation in React.',
                'category': 'Web Dev', 'difficulty': 'Hard',
                'model_answer': 'The Virtual DOM is a lightweight memory representation of the real DOM. When state changes, React updates the virtual DOM, compares it with the previous snapshot (diffing), and batch-updates only the changed elements in the real DOM (reconciliation) for efficiency.',
                'keywords': 'virtual dom,react,diffing,reconciliation,re-render,memory,reconciler'
            },
            {
                'text': 'What are JavaScript closures and how are they used practically?',
                'category': 'Web Dev', 'difficulty': 'Medium',
                'model_answer': 'A closure is a function that retains access to variables from its outer lexical scope even after the outer function has completed execution. Practically, closures are used to create private variables, module patterns, and event handlers.',
                'keywords': 'closures,scope,lexical,variables,outer,private,retains'
            },
            {
                'text': 'Explain the JavaScript Event Loop, microtasks, and macrotasks.',
                'category': 'Web Dev', 'difficulty': 'Hard',
                'model_answer': 'The Event Loop checks the call stack and dequeues callback queues. Microtasks (promises) are executed completely before the next event loop tick, while macrotasks (setTimeout, setInterval) are executed one at a time. The stack must be empty first.',
                'keywords': 'event loop,microtasks,macrotasks,stack,promises,callback,queue'
            }
        ])
        
        # ==========================================
        # SQL DATABASE STREAM (10 Questions)
        # ==========================================
        questions_to_seed.extend([
            {
                'text': 'What is the difference between INNER JOIN and LEFT JOIN in SQL?',
                'category': 'SQL', 'difficulty': 'Easy',
                'model_answer': 'INNER JOIN returns records that have matching values in both tables. LEFT JOIN (or LEFT OUTER JOIN) returns all records from the left table, and the matched records from the right table. If there is no match, the result is NULL on the right side.',
                'keywords': 'inner,left,join,null,matching,tables,right'
            },
            {
                'text': 'Explain what database normalization is and discuss 1NF, 2NF, and 3NF.',
                'category': 'SQL', 'difficulty': 'Medium',
                'model_answer': 'Database normalization is the process of structuring a relational database to reduce data redundancy and improve data integrity. 1NF requires atomic values and no repeating groups. 2NF requires being in 1NF and having all non-key attributes fully dependent on the primary key. 3NF requires being in 2NF and having no transitive dependencies.',
                'keywords': 'normalization,redundancy,integrity,1nf,2nf,3nf,dependency,primary key'
            },
            {
                'text': 'What are transactions in databases, and what are ACID properties?',
                'category': 'SQL', 'difficulty': 'Hard',
                'model_answer': 'A transaction is a logical unit of database processing. ACID properties ensure database reliability: Atomicity (all or nothing succeeds), Consistency (database rules maintained), Isolation (transactions do not interfere), and Durability (saved permanently).',
                'keywords': 'transactions,acid,atomicity,consistency,isolation,durability'
            },
            {
                'text': 'What is the difference between the GROUP BY and HAVING clauses in SQL?',
                'category': 'SQL', 'difficulty': 'Easy',
                'model_answer': 'GROUP BY groups rows that have the same values into summary rows. HAVING filters groups created by the GROUP BY clause based on aggregate values (like SUM, AVG). WHERE filters individual rows before grouping occurs.',
                'keywords': 'group by,having,aggregate,filter,where,rows,groups'
            },
            {
                'text': 'What is SQL Injection and how can database developers prevent it?',
                'category': 'SQL', 'difficulty': 'Medium',
                'model_answer': 'SQL Injection is a vulnerability where an attacker injects malicious SQL queries into input fields, executing arbitrary database commands. It is prevented by using Parameterized Queries (prepared statements) and ORM libraries that sanitize user inputs.',
                'keywords': 'sql injection,prepared statements,parameterized,orm,sanitize,input,vulnerability'
            },
            {
                'text': 'Explain the difference between a clustered and a non-clustered index.',
                'category': 'SQL', 'difficulty': 'Hard',
                'model_answer': 'A clustered index determines the physical order of data rows in a table (only one allowed). A non-clustered index stores index pointers in a separate structure, referencing the actual data rows. Clustered indexes are faster for range queries.',
                'keywords': 'clustered,non-clustered,index,physical order,pointers,structure,speed'
            },
            {
                'text': 'What is the difference between a Primary Key and a Unique Key constraint?',
                'category': 'SQL', 'difficulty': 'Easy',
                'model_answer': 'A Primary Key uniquely identifies each row in a table, must contain unique values, and cannot accept NULL values (only one per table). A Unique constraint also enforces uniqueness, but allows NULL values and multiple constraints per table.',
                'keywords': 'primary key,unique,null,constraint,identifies,multiple,nullable'
            },
            {
                'text': 'Compare Stored Procedures and User Defined Functions (UDF) in databases.',
                'category': 'SQL', 'difficulty': 'Medium',
                'model_answer': 'Stored Procedures can perform DML operations, return multiple values or output parameters, and cannot be used inside SELECT queries. Functions must return a single value or table, cannot modify database state, and can be embedded in SELECT queries.',
                'keywords': 'procedure,functions,select,return,dml,modify,side-effects'
            },
            {
                'text': 'What are Common Table Expressions (CTE) and how do they differ from Subqueries?',
                'category': 'SQL', 'difficulty': 'Medium',
                'model_answer': 'A Common Table Expression (CTE) is a temporary result set defined within the execution scope of a query using the WITH syntax. It is more readable, can be referenced multiple times, and supports recursion, unlike inline nested Subqueries.',
                'keywords': 'cte,with,subquery,readable,recursion,temporary,set'
            },
            {
                'text': 'Compare Relational (SQL) and Non-Relational (NoSQL) databases.',
                'category': 'SQL', 'difficulty': 'Hard',
                'model_answer': 'Relational databases use structured tables, schemas, and SQL, prioritizing consistency (ACID). NoSQL databases use flexible formats (document, key-value, graph) and partition-tolerance, prioritizing scalability and performance (BASE).',
                'keywords': 'sql,nosql,relational,schema,document,acid,scale,key-value'
            }
        ])
        
        # ==========================================
        # ENGINEERING (B.Tech) STREAM (10 Questions)
        # ==========================================
        questions_to_seed.extend([
            {
                'text': 'Explain the basic principles of PLC (Programmable Logic Controller) and how it is used in industrial automation.',
                'category': 'Engineering', 'difficulty': 'Medium',
                'model_answer': 'A Programmable Logic Controller (PLC) is an industrial computer control system that continuously monitors the state of input devices (sensors) and makes decisions based upon a custom program (usually written in Ladder Logic) to control the state of output devices (actuators, motors, valves). It is key for high-reliability industrial automation.',
                'keywords': 'plc,controller,ladder logic,automation,sensors,inputs,outputs,actuators'
            },
            {
                'text': 'What are the core steps to configure and build a basic 2D design in AutoCAD?',
                'category': 'Engineering', 'difficulty': 'Easy',
                'model_answer': 'To set up a 2D drawing in AutoCAD, you first set the drawing Units and Limits. Then, you construct distinct Layers (e.g., for dimensions, outlines, text) and assign color codes. You draw the geometry using precision commands like Ortho and Object Snap, apply Dimensions, and finally structure a layout viewport for printing.',
                'keywords': 'autocad,units,limits,layers,dimensions,viewport,layout,draw'
            },
            {
                'text': 'What is MATLAB and how are matrix operations handled in it?',
                'category': 'Engineering', 'difficulty': 'Easy',
                'model_answer': 'MATLAB (Matrix Laboratory) is a programming platform designed for vector and matrix computations. In MATLAB, variables default to multi-dimensional arrays, meaning operations like matrix multiplication, transpose, and solvers are executed natively using optimized LAPACK/BLAS linear algebra libraries.',
                'keywords': 'matlab,matrix,vectors,linear algebra,arrays,multiplication,native'
            },
            {
                'text': 'Explain the role of sensors, actuators, and microcontrollers in an IoT (Internet of Things) system architecture.',
                'category': 'Engineering', 'difficulty': 'Medium',
                'model_answer': 'In IoT systems, sensors gather physical analog data (like temperature) and convert it to digital signals. The microcontroller (e.g. ESP32) processes this data and transmits it to the cloud. Actuators receive commands back from the controller to physically adjust the environment (like turning on a fan).',
                'keywords': 'iot,sensors,actuators,microcontroller,analog,digital,cloud,data'
            },
            {
                'text': 'What is an Embedded System, and how do Arduino and Raspberry Pi differ in application?',
                'category': 'Engineering', 'difficulty': 'Medium',
                'model_answer': 'An Embedded System is a dedicated controller combining hardware and software for a specific function. Arduino is a microcontroller board that runs single-program bare metal tasks. Raspberry Pi is a fully fledged single-board computer running an OS (Linux), suitable for complex multitasking.',
                'keywords': 'embedded,arduino,raspberry pi,microcontroller,operating system,multitasking,bare metal'
            },
            {
                'text': 'Explain what a PID Controller is and what the P, I, and D parameters stand for.',
                'category': 'Engineering', 'difficulty': 'Hard',
                'model_answer': 'A PID (Proportional-Integral-Derivative) controller is a control loop feedback mechanism. P (Proportional) adjusts output based on current error. I (Integral) adjusts based on the accumulation of past errors to eliminate steady-state offset. D (Derivative) predicts future error based on rate of change.',
                'keywords': 'pid,proportional,integral,derivative,error,feedback,controller'
            },
            {
                'text': 'What is parametric modeling in SolidWorks and why is it important in mechanical design?',
                'category': 'Engineering', 'difficulty': 'Medium',
                'model_answer': 'Parametric modeling uses geometric relations and dimensions (parameters) to define the CAD model. If a single dimension parameter is updated, all associated elements in parts, assemblies, and 2D engineering drawings adjust automatically, saving time.',
                'keywords': 'parametric,solidworks,dimension,parameters,cad,assembly,relations'
            },
            {
                'text': 'Explain what Finite Element Analysis (FEA) is and its application in engineering structural design.',
                'category': 'Engineering', 'difficulty': 'Hard',
                'model_answer': 'Finite Element Analysis (FEA) is a numerical method to simulate physical behaviors (like stress, heat flow, or vibration). It breaks down a complex CAD structure into small, simple elements (mesh) and solves mathematical equations to predict failure regions.',
                'keywords': 'fea,element,mesh,numerical,simulate,stress,equations,structural'
            },
            {
                'text': 'What is the difference between three-phase and single-phase AC electricity?',
                'category': 'Engineering', 'difficulty': 'Hard',
                'model_answer': 'Single-phase AC power uses two wires (phase and neutral) and delivers power that peaks and drops cyclically. Three-phase AC power uses three active wires carrying currents offset by 120 degrees, delivering constant, non-pulsating power ideal for heavy industrial motors.',
                'keywords': 'three-phase,single-phase,ac,power,wires,offset,industrial,pulsating'
            },
            {
                'text': 'Describe the differences between the Carnot Cycle and the Rankine Cycle in thermodynamics.',
                'category': 'Engineering', 'difficulty': 'Hard',
                'model_answer': 'The Carnot Cycle is an idealized, reversible thermodynamic cycle that defines maximum theoretical efficiency. The Rankine Cycle is a practical thermodynamic cycle modeling steam power generation, which incorporates real irreversibilities in pumps, boilers, and turbines.',
                'keywords': 'carnot,rankine,thermodynamics,efficiency,theoretical,reversible,steam,turbine'
            }
        ])
        
        # ==========================================
        # BUSINESS (MBA/BBA) STREAM (10 Questions)
        # ==========================================
        questions_to_seed.extend([
            {
                'text': 'How do you approach solving a business case study, and what frameworks do you use?',
                'category': 'Business', 'difficulty': 'Medium',
                'model_answer': 'I approach a business case by first defining the core problem statement, then structuring the analysis using a framework (like MECE, Porter Five Forces, or SWOT). I gather qualitative/quantitative data, formulate a hypothesis, evaluate alternative scenarios, and synthesize a structured recommendation with clear implementation steps.',
                'keywords': 'case study,framework,swot,porter,hypothesis,analysis,synthesis,recommendation'
            },
            {
                'text': 'How would you structure a marketing campaign dashboard in Power BI?',
                'category': 'Business', 'difficulty': 'Easy',
                'model_answer': 'To build a campaign dashboard, I connect and load marketing sources (e.g. Google Analytics, CRM data), design a clean data model with defined table relationships, and create key performance metrics like ROI, CTR, and Conversion Rates. I then display them using KPI cards, line charts for trends, and slicers for campaign segment filtering.',
                'keywords': 'power bi,dashboard,metrics,roi,conversion,data model,slicers,visualizations'
            },
            {
                'text': 'What is the difference between VLOOKUP and INDEX-MATCH in Microsoft Excel?',
                'category': 'Business', 'difficulty': 'Easy',
                'model_answer': 'VLOOKUP searches vertically in the first column of a table array and retrieves data to the right. INDEX-MATCH combines the INDEX function (returns value at row/col coordinate) and MATCH function (finds row coordinate), allowing lookups to the left and faster executions.',
                'keywords': 'vlookup,index,match,lookup,row,coordinate,left,excel'
            },
            {
                'text': 'Explain the stages of the Product Life Cycle (PLC).',
                'category': 'Business', 'difficulty': 'Easy',
                'model_answer': 'The Product Life Cycle consists of four primary stages: 1. Introduction (launching, high marketing cost), 2. Growth (sales rise, competitors enter), 3. Maturity (sales peak, price wars), and 4. Decline (sales drop, product phased out or reinvented).',
                'keywords': 'plc,introduction,growth,maturity,decline,sales,product life cycle'
            },
            {
                'text': 'What is a SWOT Analysis and how do you apply it to a business strategy?',
                'category': 'Business', 'difficulty': 'Easy',
                'model_answer': 'SWOT stands for Strengths, Weaknesses (internal), Opportunities, and Threats (external). It is applied to matching internal capabilities against external forces to identify strategic gaps, define risk response plans, and allocate resources.',
                'keywords': 'swot,strengths,weaknesses,opportunities,threats,internal,external,strategy'
            },
            {
                'text': 'Explain the Marketing Mix and the 4 Ps.',
                'category': 'Business', 'difficulty': 'Medium',
                'model_answer': 'The 4 Ps of the Marketing Mix are Product (what you sell), Price (cost strategies), Place (distribution channels), and Promotion (advertising, PR). They must be aligned to target user segments to construct a comprehensive marketing strategy.',
                'keywords': '4 ps,product,price,place,promotion,marketing mix,strategy'
            },
            {
                'text': 'Explain Porter\'s Five Forces framework and how it measures industry attractiveness.',
                'category': 'Business', 'difficulty': 'Medium',
                'model_answer': 'Porter\'s Five Forces are: Threat of New Entrants, Bargaining Power of Buyers, Bargaining Power of Suppliers, Threat of Substitutes, and Industry Rivalry. It assesses competition levels to determine long-term profit potential in an industry.',
                'keywords': 'porter,five forces,entrants,buyers,suppliers,substitutes,rivalry,attractiveness'
            },
            {
                'text': 'Describe the three primary financial statements and how they connect.',
                'category': 'Business', 'difficulty': 'Hard',
                'model_answer': 'The three financial statements are the Income Statement (revenues/expenses over time), Balance Sheet (assets/liabilities at a point in time), and Cash Flow Statement (cash movements). Net Income from Income statement flows into equity on the Balance sheet and starts the operating cash flows.',
                'keywords': 'income statement,balance sheet,cash flow,assets,liabilities,net income,statements'
            },
            {
                'text': 'Explain Return on Investment (ROI) and how to calculate it.',
                'category': 'Business', 'difficulty': 'Easy',
                'model_answer': 'Return on Investment (ROI) is a performance measure of investment efficiency. It is calculated by dividing the net profit of the investment (Gain from Investment minus Cost of Investment) by the Cost of Investment, expressed as a percentage.',
                'keywords': 'roi,return,investment,gain,cost,profit,percentage'
            },
            {
                'text': 'Explain the difference between Customer Lifetime Value (CLV) and Customer Acquisition Cost (CAC).',
                'category': 'Business', 'difficulty': 'Hard',
                'model_answer': 'Customer Lifetime Value (CLV) is the total net revenue a business expects from a single customer account over time. Customer Acquisition Cost (CAC) is the total marketing cost spent to acquire that customer. A healthy business model requires CLV to be at least 3x CAC.',
                'keywords': 'clv,cac,lifetime value,acquisition cost,ratio,revenue,marketing'
            }
        ])
        
        # ==========================================
        # ACCOUNTING (B.Com/M.Com) STREAM (10 Questions)
        # ==========================================
        questions_to_seed.extend([
            {
                'text': 'Explain the concept of Input Tax Credit in GST (Goods and Services Tax) accounting.',
                'category': 'Accounting', 'difficulty': 'Medium',
                'model_answer': 'Input Tax Credit (ITC) allows businesses to reduce the tax they owe on sales by the amount of tax they have already paid on purchases. In double-entry bookkeeping, the GST paid on purchases (Input GST) is recorded as a current asset, while GST collected on sales (Output GST) is a liability. The net liability paid is Output GST minus Input GST.',
                'keywords': 'gst,tax,input tax credit,purchase,sale,liability,asset,debit,credit'
            },
            {
                'text': 'What is bank reconciliation and why is it necessary in corporate bookkeeping?',
                'category': 'Accounting', 'difficulty': 'Easy',
                'model_answer': 'Bank reconciliation is the process of matching the balances in an entity\'s accounting records for a cash account to the corresponding information on a bank statement. It is necessary to detect errors, locate unrecorded transactions (like bank charges or direct deposits), identify outstanding checks/deposits, and prevent fraud.',
                'keywords': 'bank,reconciliation,statement,ledger,balance,checks,deposits,errors'
            },
            {
                'text': 'Explain the three golden rules of double-entry accounting.',
                'category': 'Accounting', 'difficulty': 'Easy',
                'model_answer': 'The three golden rules of double-entry accounting are: 1. Personal Account: Debit the receiver, credit the giver. 2. Real Account: Debit what comes in, credit what goes out. 3. Nominal Account: Debit all expenses/losses, credit all incomes/gains.',
                'keywords': 'golden rules,debit,credit,personal,real,nominal,double-entry'
            },
            {
                'text': 'Compare Straight Line Method (SLM) and Written Down Value (WDV) methods of depreciation.',
                'category': 'Accounting', 'difficulty': 'Medium',
                'model_answer': 'Straight Line Method (SLM) charges a constant depreciation amount every year over the asset\'s life. Written Down Value (WDV) applies a fixed percentage to the declining book value of the asset each year, resulting in higher depreciation charges in early years.',
                'keywords': 'slm,wdv,depreciation,straight line,written down,declining,percentage'
            },
            {
                'text': 'What is the difference between a Trial Balance and a Balance Sheet?',
                'category': 'Accounting', 'difficulty': 'Easy',
                'model_answer': 'A Trial Balance is an internal worksheet listing all general ledger account balances to test that debits equal credits. A Balance Sheet is a formal financial statement summarizing assets, liabilities, and equity, verifying the accounting equation.',
                'keywords': 'trial balance,balance sheet,internal,ledger,assets,liabilities,debit,credit'
            },
            {
                'text': 'Explain the difference between Accounts Receivable and Accounts Payable.',
                'category': 'Accounting', 'difficulty': 'Easy',
                'model_answer': 'Accounts Receivable is an asset account representing money owed to the business by clients for goods sold on credit. Accounts Payable is a liability account representing money the business owes to suppliers for purchases made on credit.',
                'keywords': 'receivable,payable,asset,liability,owed,purchases,credit'
            },
            {
                'text': 'What is Working Capital, and how is it managed?',
                'category': 'Accounting', 'difficulty': 'Medium',
                'model_answer': 'Working Capital is the difference between current assets and current liabilities. It is managed by optimizing inventory cycles, collecting accounts receivable promptly, extending accounts payable strategically, and maintaining sufficient cash for daily operations.',
                'keywords': 'working capital,current assets,liabilities,inventory,liquidity,cash'
            },
            {
                'text': 'Compare Internal Audit and External Audit in corporate finance.',
                'category': 'Accounting', 'difficulty': 'Medium',
                'model_answer': 'Internal Audit is conducted by company employees to assess internal controls, risk management, and operational efficiency. External Audit is conducted by an independent CPA firm to verify that financial statements represent a true and fair view.',
                'keywords': 'audit,internal,external,independent,controls,compliance,statements'
            },
            {
                'text': 'Explain the methods of valuing goodwill in accounting.',
                'category': 'Accounting', 'difficulty': 'Hard',
                'model_answer': 'Goodwill is valued using methods like: 1. Average Profits Method (average profit multiplied by years of purchase), 2. Super Profits Method (excess profits over normal return capitalized), and 3. Capitalization Method (total capitalized value minus net assets).',
                'keywords': 'goodwill,average profits,super profits,capitalization,valuation,assets'
            },
            {
                'text': 'Compare Cash System of accounting and Accrual System of accounting.',
                'category': 'Accounting', 'difficulty': 'Medium',
                'model_answer': 'Cash accounting records revenue when cash is received and expenses when cash is paid. Accrual accounting records revenue when earned and expenses when incurred, matching revenues with associated costs in the same period.',
                'keywords': 'cash,accrual,earned,incurred,revenue,expenses,matching'
            }
        ])
        
        # ==========================================
        # CLINICAL (MBBS/NURSING) STREAM (10 Questions)
        # ==========================================
        questions_to_seed.extend([
            {
                'text': 'Explain the clinical ethics concept of Informed Consent and its essential requirements.',
                'category': 'Clinical', 'difficulty': 'Hard',
                'model_answer': 'Informed Consent is a clinical ethics requirement ensuring patient autonomy. It requires three conditions: Disclosure (providing details of diagnosis, treatment risks, and alternatives), Comprehension (ensuring the patient understands the details), and Voluntariness (free from coercion). The patient must have decision-making capacity to give valid consent.',
                'keywords': 'informed consent,ethics,disclosure,comprehension,voluntariness,autonomy,patient,capacity'
            },
            {
                'text': 'What is the role of HIS (Hospital Information System) in clinical documentation?',
                'category': 'Clinical', 'difficulty': 'Easy',
                'model_answer': 'A Hospital Information System (HIS) is a comprehensive database system designed to manage clinical, financial, and administrative operations. In clinical documentation, it enables electronic health records (EHR) management, ordering laboratory tests, checking drug interactions, tracking patient histories, and ensuring secure billing audits.',
                'keywords': 'his,clinical,documentation,ehr,patient,database,interactions,electronic'
            },
            {
                'text': 'What measures must healthcare institutions implement to ensure Electronic Health Records (EHR) security and patient privacy?',
                'category': 'Clinical', 'difficulty': 'Medium',
                'model_answer': 'Security of EHR is ensured by Role-Based Access Controls (restricting view to authorized staff), data encryption (in transit and at rest), audit logs to track viewing history, secure user authentication, and adhering to HIPAA and health privacy frameworks.',
                'keywords': 'ehr,security,privacy,access control,encryption,audit logs,hipaa'
            },
            {
                'text': 'Explain the four core principles of Biomedical Ethics.',
                'category': 'Clinical', 'difficulty': 'Hard',
                'model_answer': 'The four principles of biomedical ethics are: 1. Autonomy (respecting the patient\'s right to choose), 2. Beneficence (acting in the patient\'s best interest), 3. Non-maleficence (doing no harm), and 4. Justice (fair distribution of healthcare resources).',
                'keywords': 'ethics,autonomy,beneficence,non-maleficence,justice,principles,harm'
            },
            {
                'text': 'Describe the standard Triage category systems used in Emergency Departments.',
                'category': 'Clinical', 'difficulty': 'Medium',
                'model_answer': 'Triage categorizes patients by urgency: 1. Resuscitation (immediate threat), 2. Emergent (minutes threshold), 3. Urgent (stable but needs prompt attention), 4. Semi-urgent (non-life threatening), and 5. Non-urgent (minor complaints, can wait).',
                'keywords': 'triage,emergency,resuscitation,emergent,urgent,categories,urgency'
            },
            {
                'text': 'Explain the concept of drug half-life and how it affects clinical dosing intervals.',
                'category': 'Clinical', 'difficulty': 'Medium',
                'model_answer': 'Drug half-life is the time required for the active drug concentration in the body to decrease by 50%. It determines dosing frequency: drugs with short half-lives require frequent dosing, while long half-life drugs are given less frequently to avoid toxicity.',
                'keywords': 'half-life,dosing,intervals,concentration,clearance,toxicity,frequency'
            },
            {
                'text': 'What is the SOAP format in patient clinical documentation?',
                'category': 'Clinical', 'difficulty': 'Easy',
                'model_answer': 'SOAP stands for: Subjective (patient\'s history and complaints), Objective (measurable physical exam findings, labs), Assessment (diagnosis and clinical reasoning), and Plan (treatment, medications, and follow-up directives).',
                'keywords': 'soap,subjective,objective,assessment,plan,documentation,clinical'
            },
            {
                'text': 'What steps should a clinician take immediately upon identifying a medical medication error?',
                'category': 'Clinical', 'difficulty': 'Medium',
                'model_answer': 'The immediate priority is patient safety: assess the patient for adverse effects and provide antidote or supportive care. Then, notify the attending physician and patient/family, document the event, and log an incident report to analyze root cause.',
                'keywords': 'error,medication,assess,notify,report,documentation,patient safety'
            },
            {
                'text': 'Explain the difference between an Adverse Drug Reaction (ADR) and a common side effect.',
                'category': 'Clinical', 'difficulty': 'Hard',
                'model_answer': 'A side effect is a known, predictable, and usually mild secondary effect of a drug at standard doses. An Adverse Drug Reaction (ADR) is an unexpected, harmful, and severe response that is not planned, often requiring stopping the medication.',
                'keywords': 'adr,adverse,side effect,predictable,unexpected,severe,harmful'
            },
            {
                'text': 'What are standard precautions for infection control in hospital environments?',
                'category': 'Clinical', 'difficulty': 'Easy',
                'model_answer': 'Standard precautions include hand hygiene before and after patient contact, proper use of Personal Protective Equipment (PPE like gloves, masks, gowns), safe injection practices, proper disposal of sharps, and routine disinfection of clinical surfaces.',
                'keywords': 'precautions,infection control,hand hygiene,ppe,gloves,sharps,disinfection'
            }
        ])
        
        # ==========================================
        # APTITUDE STREAM (10 Questions)
        # ==========================================
        questions_to_seed.extend([
            {
                'text': 'Solve this quantitative reasoning problem: 10 workers complete a project in 15 days. If only 6 workers are available, how many days will they take?',
                'category': 'Aptitude', 'difficulty': 'Medium',
                'model_answer': 'This problem uses inverse proportion (more workers = fewer days). The total work is measured in worker-days: 10 workers * 15 days = 150 worker-days. To find the days taken by 6 workers, divide total work by the number of workers: 150 worker-days / 6 workers = 25 days. They will take 25 days.',
                'keywords': '25,inverse,proportion,workers,days,worker-days,ratio,formula'
            },
            {
                'text': 'If you roll two fair six-sided dice, what is the probability that the sum of the numbers rolled is exactly 7?',
                'category': 'Aptitude', 'difficulty': 'Easy',
                'model_answer': 'There are 36 total outcomes when rolling two dice (6 * 6). The outcomes that sum to 7 are: (1,6), (2,5), (3,4), (4,3), (5,2), and (6,1) - exactly 6 favorable outcomes. The probability is 6 / 36, which simplifies to 1/6 (or approximately 16.7%).',
                'keywords': '1/6,16.7,probability,outcomes,dice,sum,combinations'
            },
            {
                'text': 'A train 120 meters long passes a platform 180 meters long in 15 seconds. What is the speed of the train in kilometers per hour (km/h)?',
                'category': 'Aptitude', 'difficulty': 'Medium',
                'model_answer': 'The total distance covered to pass the platform is train length + platform length: 120 + 180 = 300 meters. The speed is distance / time: 300m / 15s = 20 m/s. To convert m/s to km/h, multiply by 3.6: 20 * 3.6 = 72 km/h. The speed is 72 km/h.',
                'keywords': '72,distance,speed,time,meters,seconds,km/h,train,platform'
            },
            {
                'text': 'Explain the difference between Simple Interest and Compound Interest formulas.',
                'category': 'Aptitude', 'difficulty': 'Easy',
                'model_answer': 'Simple Interest is calculated only on the principal amount: SI = P * R * T. Compound Interest is calculated on the principal plus accumulated interest of previous periods, calculated using the formula: A = P(1 + R/n)^(n*t).',
                'keywords': 'simple interest,compound,interest,principal,formula,accumulated'
            },
            {
                'text': 'In how many ways can a committee of 3 members be selected from a group of 8 candidates?',
                'category': 'Aptitude', 'difficulty': 'Medium',
                'model_answer': 'Since order does not matter in selection, we use combination formula: nCr = n! / (r! * (n-r)!). Here, 8C3 = 8! / (3! * 5!) = (8 * 7 * 6) / (3 * 2 * 1) = 56 ways. There are 56 ways to select the committee.',
                'keywords': '56,combination,selection,formula,factorial,committee'
            },
            {
                'text': 'Complete the logical sequence: 2, 6, 12, 20, 30, ?. What is the next number and why?',
                'category': 'Aptitude', 'difficulty': 'Easy',
                'model_answer': 'The difference between consecutive numbers increases by 2: 6-2=4, 12-6=6, 20-12=8, 30-20=10. The next difference must be 12. Therefore, the next number is 30 + 12 = 42. Alternatively, the pattern is n^2 + n for n=1,2,3,4,5,6, where 6^2 + 6 = 42.',
                'keywords': '42,sequence,difference,pattern,consecutive,increases'
            },
            {
                'text': 'Analyze this syllogism: "All software engineers can code. Some painters are software engineers." What logically follows regarding painters?',
                'category': 'Aptitude', 'difficulty': 'Easy',
                'model_answer': 'Since all software engineers can code, and some painters are software engineers, it logically follows that some painters can code. The intersection between painters and software engineers ensures they share the coding attribute.',
                'keywords': 'syllogism,logic,painters,code,intersection,engineers'
            },
            {
                'text': 'A company\'s sales grew from $50,000 to $65,000 in one year. What is the percentage growth rate of sales?',
                'category': 'Aptitude', 'difficulty': 'Easy',
                'model_answer': 'The growth in sales is $65,000 - $50,000 = $15,000. The growth rate is calculated by dividing growth by initial sales: $15,000 / $50,000 = 0.30. Expressed as a percentage, the growth rate is 30%.',
                'keywords': '30,percentage,growth,initial,sales,ratio'
            },
            {
                'text': 'How do you calculate the weighted average of three data segments with values 10, 15, and 20, and weights of 50%, 30%, and 20%?',
                'category': 'Aptitude', 'difficulty': 'Medium',
                'model_answer': 'Multiply each value by its corresponding weight and sum the results: (10 * 0.50) + (15 * 0.30) + (20 * 0.20) = 5.0 + 4.5 + 4.0 = 13.5. The weighted average is 13.5.',
                'keywords': '13.5,weighted,average,weights,sum,multiply,segments'
            },
            {
                'text': 'The sum of ages of a father and son is 56 years. After 4 years, the father\'s age will be three times the son\'s. Find their current ages.',
                'category': 'Aptitude', 'difficulty': 'Medium',
                'model_answer': 'Let son\'s current age be x, father\'s be 56-x. In 4 years, son is x+4, father is 60-x. The equation is: 60-x = 3(x+4) => 60-x = 3x+12 => 4x=48 => x=12. The son is 12 years old, and the father is 44 years old.',
                'keywords': '12,44,age,son,father,equation,sum,years'
            }
        ])
        
        # ==========================================
        # BEHAVIORAL / HR STREAM (10 Questions)
        # ==========================================
        questions_to_seed.extend([
            {
                'text': 'Describe a time when you had a conflict with a teammate and how you handled it.',
                'category': 'Behavioral', 'difficulty': 'Medium',
                'model_answer': 'Conflict resolution is best handled by active listening, remaining objective, and initiating a private conversation. I discuss the issue calmly, focus on the project goals rather than personal differences, search for a mutual compromise, and if necessary, agree on a path forward or check with a project lead.',
                'keywords': 'conflict,resolution,communication,listen,compromise,teammate,professional'
            },
            {
                'text': 'How do you prioritize your tasks when handling multiple projects with tight deadlines?',
                'category': 'Behavioral', 'difficulty': 'Easy',
                'model_answer': 'I prioritize tasks using methods like the Eisenhower Matrix, grouping tasks into urgent vs. important. I establish clear timelines, break projects into smaller milestones, communicate bottlenecks early, and use tools like Trello or Todo lists to keep track of daily goals.',
                'keywords': 'priority,matrix,deadlines,planning,milestones,trello,todo,timeline'
            },
            {
                'text': 'Describe a significant mistake you made in a past project and what you learned from it.',
                'category': 'Behavioral', 'difficulty': 'Medium',
                'model_answer': 'I admit the mistake immediately to the team to minimize impact, formulate a recovery plan, and correct the error. I then analyze why it occurred and set up check safeguards (like automated testing or review sheets) to prevent it from repeating.',
                'keywords': 'mistake,admit,correct,prevent,safeguards,testing,recovery,learned'
            },
            {
                'text': 'How do you handle working under tight pressure or stressful deadlines?',
                'category': 'Behavioral', 'difficulty': 'Easy',
                'model_answer': 'I handle pressure by staying organized, breaking the remaining tasks into hourly check goals, and eliminating distractions. I focus on delivering a minimum viable feature first, communicate progress clearly, and maintain deep breathing exercises.',
                'keywords': 'pressure,stress,organized,goals,focus,distractions,communicate'
            },
            {
                'text': 'Describe how you would deal with an extremely difficult or unhappy client.',
                'category': 'Behavioral', 'difficulty': 'Medium',
                'model_answer': 'I remain calm and let the client explain their complaints fully without interruption. I show clinical empathy, acknowledge the issue, outline concrete steps to investigate, present clear alternatives, and agree on a timeline for the resolution.',
                'keywords': 'client,empathy,calm,unhappy,listen,alternatives,timeline,resolution'
            },
            {
                'text': 'Give an example of a time when you showed leadership or took the initiative in a project.',
                'category': 'Behavioral', 'difficulty': 'Medium',
                'model_answer': 'When I noticed a gap in our project documentation that delayed onboarding, I took initiative to set up a centralized Wiki. I gathered templates, collaborated with devs to write guidelines, and presented the wiki to the lead, which reduced onboarding time by 30%.',
                'keywords': 'leadership,initiative,gap,onboarding,wiki,collaboration,guide'
            },
            {
                'text': 'Where do you see yourself professionally in the next five years?',
                'category': 'Behavioral', 'difficulty': 'Easy',
                'model_answer': 'In five years, I aim to master my technical stream (e.g. backend architecture), take on larger project ownership roles, and mentor junior developers. I want to contribute to strategic decisions and continue learning emerging technologies.',
                'keywords': 'five years,mentor,ownership,technical,grow,leadership,strategic'
            },
            {
                'text': 'How do you explain a complex technical concept to a non-technical stakeholder?',
                'category': 'Behavioral', 'difficulty': 'Easy',
                'model_answer': 'I explain technical terms by avoiding jargon and using real-world analogies that relate to the stakeholder\'s domain. I focus on the business impact or user experience benefits, and check frequently for understanding using visual flow diagrams.',
                'keywords': 'stakeholder,analogy,jargon,simplify,impact,diagram,explain'
            },
            {
                'text': 'Have you ever disagreed with a manager\'s decision, and how did you approach the situation?',
                'category': 'Behavioral', 'difficulty': 'Medium',
                'model_answer': 'I approach disagreements privately and objectively. I present my concerns backed by data or alternative solutions, focus on project risks, and listen to the manager\'s perspective. If the manager maintains their decision, I align and execute it professionally.',
                'keywords': 'disagree,manager,privately,data,objective,execute,align,professional'
            },
            {
                'text': 'How do you adapt when a project\'s requirements change suddenly mid-cycle?',
                'category': 'Behavioral', 'difficulty': 'Medium',
                'model_answer': 'I adapt by pausing development on outdated requirements, assessing the impact of the new changes on the timeline, and aligning with the team. I prioritize refactoring existing structures and re-plan sprints to accommodate the pivot efficiently.',
                'keywords': 'adapt,requirements,change,impact,refactor,sprints,align,schedules'
            }
        ])

        # Commit all 90 questions to database
        for q_data in questions_to_seed:
            db.session.add(InterviewQuestion(**q_data))
        db.session.commit()
        print(f"Clean seed completed. Total questions in database: {InterviewQuestion.query.count()}")
