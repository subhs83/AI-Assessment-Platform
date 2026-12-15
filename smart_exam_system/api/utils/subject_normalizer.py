
import re
import unicodedata


def _subject_key(value):
    """
    Convert subject names into comparable keys.

    Examples:
        S.St.             -> s st
        SOCIAL-STUDIES    -> social studies
        Computer Science  -> computer science
    """
    value = unicodedata.normalize("NFKC", value)
    value = value.casefold().strip()

    # Treat punctuation and symbols as separators.
    value = re.sub(r"[^\w\s]", " ", value)

    # Normalize multiple spaces.
    return " ".join(value.split())


# Canonical subject names and their accepted aliases.
SUBJECT_ALIASES = {

    # Mathematics
    "Mathematics": [
        "math", "maths", "mathematics",
        "basic mathematics", "basic maths",
        "advanced mathematics", "advanced maths",
        "applied mathematics", "applied maths",
        "elementary mathematics",
    ],

    # Environmental Studies
    "Environmental Studies": [
        "evs", "environmental studies",
        "environment studies", "environmental science",
    ],

    # General Science
    "Science": [
        "science", "general science",
        "integrated science", "general sciences",
    ],

    # Physics
    "Physics": [
        "physics", "applied physics",
    ],

    # Chemistry
    "Chemistry": [
        "chemistry", "applied chemistry",
    ],

    # Biology
    "Biology": [
        "biology", "bio", "life science",
        "life sciences", "biological science",
        "biological sciences",
    ],

    # Social Science
    "Social Science": [
        "sst", "s st", "social studies",
        "social study", "social science",
        "social sciences", "social studies and science",
    ],

    # History
    "History": [
        "history", "ancient history",
        "modern history", "world history",
        "indian history",
    ],

    # Geography
    "Geography": [
        "geography", "geo",
        "physical geography", "human geography",
    ],

    # Civics and Political Science
    "Political Science": [
        "civics", "political science",
        "politics", "political studies",
    ],

    # Economics
    "Economics": [
        "economics", "economy",
        "basic economics", "applied economics",
    ],

    # English
    "English": [
        "english", "english language",
        "english literature", "english grammar",
        "communicative english", "functional english",
        "english communication",
    ],

    # Hindi
    "Hindi": [
        "hindi", "hindi language",
        "hindi literature", "hindi grammar",
    ],

    # Sanskrit
    "Sanskrit": [
        "sanskrit", "sanskrit language",
        "sanskrit literature",
    ],

    # Urdu
    "Urdu": [
        "urdu", "urdu language", "urdu literature",
    ],

    # Other Indian and foreign languages
    "Bengali": ["bengali", "bangla"],
    "Marathi": ["marathi"],
    "Gujarati": ["gujarati"],
    "Punjabi": ["punjabi"],
    "Tamil": ["tamil"],
    "Telugu": ["telugu"],
    "Kannada": ["kannada"],
    "Malayalam": ["malayalam"],
    "Odia": ["odia", "oriya"],
    "Assamese": ["assamese"],
    "Kashmiri": ["kashmiri"],
    "French": ["french"],
    "German": ["german"],
    "Spanish": ["spanish"],
    "Arabic": ["arabic"],
    "Japanese": ["japanese"],
    "Chinese": ["chinese"],

    # Computer Science
    "Computer Science": [
        "computer science", "computer",
        "computers", "computer studies",
        "computer education", "computer applications",
        "computer application",
    ],

    # Information Technology
    "Information Technology": [
        "it", "i t", "information technology",
        "information and technology",
    ],

    # Informatics Practices
    "Informatics Practices": [
        "ip", "informatics practices",
        "informatics practice",
    ],

    # Artificial Intelligence
    "Artificial Intelligence": [
        "ai", "a i", "artificial intelligence",
        "introduction to artificial intelligence",
    ],

    # Data Science
    "Data Science": [
        "data science", "data analytics",
        "data analysis",
    ],

    # Accountancy
    "Accountancy": [
        "accountancy", "accounting",
        "accounts", "financial accounting",
    ],

    # Business Studies
    "Business Studies": [
        "business studies", "business study",
        "business management",
    ],

    # Commerce
    "Commerce": [
        "commerce", "commercial studies",
    ],

    # Entrepreneurship
    "Entrepreneurship": [
        "entrepreneurship", "entrepreneurial studies",
    ],

    # Psychology
    "Psychology": [
        "psychology", "applied psychology",
    ],

    # Sociology
    "Sociology": [
        "sociology",
    ],

    # Philosophy
    "Philosophy": [
        "philosophy",
    ],

    # Political / Legal Studies
    "Legal Studies": [
        "legal studies", "law",
    ],

    # Statistics
    "Statistics": [
        "statistics", "statistical methods",
    ],

    # Physical Education
    "Physical Education": [
        "pe", "p e", "physical education",
        "physical training", "health and physical education",
        "health education",
    ],

    # Art and Drawing
    "Art Education": [
        "art", "arts", "drawing",
        "painting", "fine arts", "visual arts",
        "art education", "craft",
    ],

    # Music
    "Music": [
        "music", "vocal music",
        "instrumental music", "music education",
    ],

    # Dance
    "Dance": [
        "dance", "dance education",
    ],

    # Home Science
    "Home Science": [
        "home science", "home economics",
    ],

    # Agriculture
    "Agriculture": [
        "agriculture", "agricultural science",
        "agricultural studies",
    ],

    # Environmental Education
    "Environmental Education": [
        "environmental education",
        "environment education",
    ],

    # General Knowledge
    "General Knowledge": [
        "gk", "g k", "general knowledge",
        "current affairs", "general awareness",
    ],

    # Moral and Value Education
    "Moral Science": [
        "moral science", "moral education",
        "value education", "values education",
        "life values", "human values",
    ],

    # General Studies
    "General Studies": [
        "general studies", "gs",
    ],

    # Work Education
    "Work Education": [
        "work education", "work experience",
        "SUPW", "socially useful productive work",
    ],

    # Robotics
    "Robotics": [
        "robotics", "robotics education",
    ],

    # Engineering Graphics
    "Engineering Graphics": [
        "engineering graphics", "engineering drawing",
        "technical drawing",
    ],

    # Design and Technology
    "Design and Technology": [
        "design and technology", "design technology",
    ],

    # Tourism
    "Tourism": [
        "tourism", "travel and tourism",
    ],

    # Retail
    "Retail": [
        "retail", "retail management",
    ],

    # Financial Literacy
    "Financial Literacy": [
        "financial literacy", "financial education",
    ],

    # Vocational Education
    "Vocational Education": [
        "vocational education", "vocational studies",
    ],
}


# Build lookup once when the module is imported.
_SUBJECT_LOOKUP = {}

for canonical_name, aliases in SUBJECT_ALIASES.items():
    _SUBJECT_LOOKUP[_subject_key(canonical_name)] = canonical_name

    for alias in aliases:
        _SUBJECT_LOOKUP[_subject_key(alias)] = canonical_name


def normalize_subject(subject):
    """
    Return a canonical subject category without changing
    the original value stored in the ExamModel.

    Unknown custom subjects remain supported.
    """

    if not isinstance(subject, str):
        return "Other"

    subject = " ".join(subject.strip().split())

    if not subject:
        return "Other"

    key = _subject_key(subject)

    # Return the standard category for known subjects.
    if key in _SUBJECT_LOOKUP:
        return _SUBJECT_LOOKUP[key]

    # Preserve custom subjects while standardizing capitalization.
    return subject.title()
