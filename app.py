import io
import pandas as pd
import streamlit as st

from core import (
    authenticate_user,
    change_password,
    extract_text_from_pdf,
    find_keyword_overlap,
    get_user_history,
    get_user_profile,
    init_db,
    normalize_email,
    rank_resumes,
    results_to_csv_bytes,
    results_to_excel_bytes,
    save_ranking_history,
    save_user,
    update_profile,
)

# --- Streamlit Page Config ---
st.set_page_config(
    page_title="TalentVector",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded"
)

# --- Initialize Session State ---
if "authenticated" not in st.session_state:
    st.session_state["authenticated"] = False
    st.session_state["user_email"] = None
    st.session_state["user_name"] = None
    st.session_state["profile_tab"] = "profile"
    st.session_state["current_page"] = "login"  # Default page: login, register, dashboard, profile


# Add custom CSS for better styling
st.markdown("""
    <style>
        .stButton>button {
            background-color: #1e90ff;
            color: white;
            font-size: 16px;
            border-radius: 5px;
            padding: 10px;
            transition: background-color 0.3s ease;
        }
        .stButton>button:hover {
            background-color: #4682b4;
        }
        .sidebar .sidebar-content {
            padding: 20px;
        }
        .stTextInput>div>div>input {
            font-size: 16px;
            border-radius: 5px;
        }
        .stTextArea>div>div>textarea {
            font-size: 16px;
            border-radius: 5px;
        }
        .stTabs>div>div>button {
            font-size: 18px;
            font-weight: bold;
            color: #1e90ff;
        }
        .stTabs>div>div>button:hover {
            color: #4682b4;
        }
        .stExpander>div>div>button {
            font-size: 16px;
            font-weight: bold;
            color: #1e90ff;
        }
    </style>
""", unsafe_allow_html=True)

# --- Main Navigation --- 
def show_login_page():
    st.sidebar.title("📝 User Login")
    st.sidebar.markdown("### Please enter your credentials to login.")
    
    login_email = st.sidebar.text_input("📧 Email", key="login_email", placeholder="Enter your email")
    login_password = st.sidebar.text_input("🔑 Password", type="password", key="login_password", placeholder="Enter your password")
    
    st.sidebar.markdown("---")
    
    col1, col2 = st.sidebar.columns(2)
    
    with col1:
        if st.button("🔐 Login", use_container_width=True):
            normalized_email = normalize_email(login_email)
            if authenticate_user(normalized_email, login_password):
                st.session_state["authenticated"] = True
                st.session_state["user_email"] = normalized_email
                profile = get_user_profile(normalized_email)
                st.session_state["user_name"] = profile["name"] if profile else ""
                st.session_state["current_page"] = "dashboard"
                st.rerun()
            else:
                st.sidebar.error("❌ Invalid email or password")
    
    with col2:
        if st.button("📝 Register", use_container_width=True):
            st.session_state["current_page"] = "register"
            st.rerun()

def show_register_page():
    st.sidebar.title("📝 User Registration")
    st.sidebar.markdown("### Create a new account to get started.")
    
    reg_email = st.sidebar.text_input("📧 Email*", key="reg_email", placeholder="Enter your email")
    reg_name = st.sidebar.text_input("👤 Full Name", key="reg_name", placeholder="Enter your full name")
    reg_password = st.sidebar.text_input("🔑 Password*", type="password", key="reg_password", placeholder="Enter your password")
    reg_confirm_password = st.sidebar.text_input("🔑 Confirm Password*", type="password", key="reg_confirm_password", placeholder="Confirm your password")
    
    st.sidebar.markdown("---")
    
    col1, col2 = st.sidebar.columns(2)
    
    with col1:
        if st.button("✅ Register", use_container_width=True):
            normalized_email = normalize_email(reg_email)
            if not normalized_email or not reg_password:
                st.sidebar.error("❌ Email and password are required")
            elif "@" not in normalized_email or "." not in normalized_email:
                st.sidebar.error("❌ Invalid email format")
            elif len(reg_password) < 6:
                st.sidebar.error("❌ Password must be at least 6 characters")
            elif reg_password != reg_confirm_password:
                st.sidebar.error("❌ Passwords do not match")
            else:
                if save_user(normalized_email, reg_password, reg_name):
                    st.sidebar.success("✅ Registration successful! You can now log in.")
                    st.session_state["current_page"] = "login"
                    st.rerun()
                else:
                    st.sidebar.warning("⚠ Email already registered. Please log in instead.")
                    st.session_state["current_page"] = "login"
                    st.rerun()
    
    with col2:
        if st.button("↩️ Back to Login", use_container_width=True):
            st.session_state["current_page"] = "login"
            st.rerun()

def show_profile_page():
    st.title("👤 User Profile")
    st.markdown("### Manage your profile information and preferences.")
    
    profile = get_user_profile(st.session_state["user_email"])
    if not profile:
        st.error("❌ Error loading profile data")
        return
    
    # Profile tabs
    profile_tab, password_tab, history_tab = st.tabs(["✏️ Edit Profile", "🔐 Change Password", "📊 History"])
    
    with profile_tab:
        st.subheader("Personal Information")
        
        name = st.text_input("Full Name", value=profile["name"] if profile["name"] else "")
        job_title = st.text_input("Job Title", value=profile["job_title"] if profile["job_title"] else "")
        company = st.text_input("Company", value=profile["company"] if profile["company"] else "")
        
        if st.button("💾 Save Profile"):
            if update_profile(profile["email"], name, job_title, company):
                st.session_state["user_name"] = name
                st.success("✅ Profile updated successfully!")
                st.rerun()
            else:
                st.error("❌ Error updating profile")
    
    with password_tab:
        st.subheader("Change Password")
        
        current_password = st.text_input("Current Password", type="password")
        new_password = st.text_input("New Password", type="password")
        confirm_new_password = st.text_input("Confirm New Password", type="password")
        
        if st.button("🔄 Update Password"):
            if not current_password or not new_password or not confirm_new_password:
                st.error("❌ All fields are required")
            elif len(new_password) < 6:
                st.error("❌ New password must be at least 6 characters")
            elif new_password != confirm_new_password:
                st.error("❌ New passwords do not match")
            else:
                success, message = change_password(profile["email"], current_password, new_password)
                if success:
                    st.success(f"✅ {message}")
                else:
                    st.error(f"❌ {message}")
    
    with history_tab:
        st.subheader("Resume Ranking History")
        
        history = get_user_history(profile["email"])
        if history.empty:
            st.info("📝 No ranking history found")
        else:
            for idx, row in history.iterrows():
                with st.expander(f"Job: {row['job_title']} - {row['timestamp']}"):
                    st.text_area("Job Description", value=row["description"], height=100, disabled=True, key=f"job_desc_{idx}")
                    try:
                        results = pd.read_json(io.StringIO(row["results"]))
                        st.dataframe(results, hide_index=True)
                    except (ValueError, TypeError):
                        st.warning("⚠ Error loading results data")



def show_dashboard():
    welcome_name = st.session_state["user_name"] or st.session_state["user_email"]

    # Title with gradient effect using HTML
    st.markdown("""
        <h2 style="
            background: -webkit-linear-gradient(45deg, #1FA2FF, #12D8FA);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            font-weight: 800;
            text-align: center;
            font-size: 2.5rem;">
            🚀 Welcome to TalentVector
        </h2>
    """, unsafe_allow_html=True)

    st.markdown(f"<div style='text-align:center; font-size:18px;'>Welcome back, <b style='color:#4CAF50'>{welcome_name}</b> 👋</div>", unsafe_allow_html=True)
    st.markdown("### ")

    # --- Job Information Section ---
    with st.container():
        st.subheader("📄 Job Information")
        st.markdown("Fill in the job details to start screening candidates.")
        job_title = st.text_input("Job Title", placeholder="e.g., Trainee Engineer", label_visibility="visible")

    st.markdown("---")

    # --- Job Description & Resume Upload ---
    st.subheader("📋 Job Description & 📂 Resume Upload")

    col1, col2 = st.columns([1.2, 1])

    with col1:
        job_description = st.text_area(
            "Job Description",
            placeholder="Paste or write the full job description here...",
            height=220,
            key="job_desc"
        )

    with col2:
        st.markdown("#### Upload Resumes")
        uploaded_files = st.file_uploader(
            "Select PDF resumes",
            type=["pdf"],
            accept_multiple_files=True,
            key="resume_files"
        )

        if uploaded_files:
            st.success(f"✅ {len(uploaded_files)} resume(s) uploaded successfully")

    st.markdown("---")

    # Optional: Next step / action button
    st.markdown("### Ready to rank candidates?")

    # --- Processing & Ranking ---
    if st.button("🔍 Rank Resumes", disabled=not (uploaded_files and job_description)):
        with st.spinner("🔍 Processing resumes..."):
            resumes = []
            file_names = []
            error_files = []
            
            # Process each resume
            for file in uploaded_files:
                text, error = extract_text_from_pdf(file)
                if error:
                    error_files.append(f"{file.name} ({error})")
                else:
                    resumes.append(text)
                    file_names.append(file.name)
            
            if error_files:
                st.warning(f"⚠ Could not process {len(error_files)} files: {', '.join(error_files)}")
            
            if resumes:
                scores = rank_resumes(job_description, resumes)
                matched_keywords = [
                    ", ".join(find_keyword_overlap(job_description, text)) or "—"
                    for text in resumes
                ]
                ranked_resumes = sorted(
                    zip(file_names, scores, matched_keywords),
                    key=lambda x: x[1],
                    reverse=True,
                )
                
                # Create results dataframe
                results_df = pd.DataFrame({
                    "Rank": range(1, len(ranked_resumes) + 1),
                    "Resume Name": [name for name, _, _ in ranked_resumes],
                    "Match Score": [f"{round(score * 100, 1)}%" for _, score, _ in ranked_resumes],
                    "Matched Keywords": [kw for _, _, kw in ranked_resumes],
                    "Raw Score": [round(score, 4) for _, score, _ in ranked_resumes]
                })
                
                # Display results
                st.subheader("🏆 Ranked Resumes")
                st.dataframe(results_df.drop(columns=["Raw Score"]), hide_index=True)
                
                # Visualize top candidates
                st.subheader("📊 Top Candidates Visualization")
                top_n = min(len(results_df), 10)  # Show top 10 or all if less than 10
                chart_data = results_df.head(top_n).copy()
                st.bar_chart(chart_data.set_index("Resume Name")["Raw Score"])
                
                # Save ranking history
                save_ranking_history(
                    st.session_state["user_email"],
                    job_title if job_title else "Unnamed Job",
                    job_description,
                    results_df
                )
                
                # Download options
                col1, col2 = st.columns(2)
                with col1:
                    csv_bytes = results_to_csv_bytes(results_df)
                    st.download_button("📥 Download CSV", csv_bytes, "ranked_resumes.csv", "text/csv")
                with col2:
                    excel_bytes = results_to_excel_bytes(results_df)
                    st.download_button(
                        "📥 Download Excel",
                        excel_bytes,
                        "ranked_resumes.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
            else:
                st.error("❌ No valid resumes to process")

# --- App Sidebar ---
def render_sidebar():
    st.sidebar.markdown("""
<h2 style="
    text-align: center;
    font-weight: bold;
    font-size: 48px;
    background: linear-gradient(90deg, #4CAF50, #2196F3);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
">
    TalentVector AI
</h2>
                        """, unsafe_allow_html=True)
    
    if st.session_state["authenticated"]:
        st.sidebar.subheader(f"👤 {st.session_state['user_email']}")
        
        # Navigation
        st.sidebar.markdown("---")
        st.sidebar.subheader("📱 Navigation")
        
        if st.sidebar.button("🏠 Dashboard", use_container_width=True):
            st.session_state["current_page"] = "dashboard"
            st.rerun()
            
        if st.sidebar.button("👤 My Profile", use_container_width=True):
            st.session_state["current_page"] = "profile"
            st.rerun()
            
        # Logout Button
        st.sidebar.markdown("---")
        if st.sidebar.button("🚪 Logout", use_container_width=True):
            st.session_state["authenticated"] = False
            st.session_state["user_email"] = None
            st.session_state["user_name"] = None
            st.session_state["current_page"] = "login"
            st.sidebar.success("👋 Logged out successfully!")
            st.rerun()

# --- Global Footer (outside sidebar) ---
def render_footer():
    st.markdown("""
        <style>
        .footer {
            position: fixed;
            left: 0;
            bottom: 0;
            width: 100%;
            background-color: #f1f1f1;
            color: #555;
            text-align: center;
            padding: 10px 0;
            font-size: 14px;
            border-top: 1px solid #ccc;
        }
        </style>
        <div class="footer">
            © 2025 AI TalentVector AI
        </div>
    """, unsafe_allow_html=True)


# --- Main App Logic ---
def main():
    # Initialize database
    init_db()
    
    render_sidebar()
    
    if not st.session_state.get("authenticated", False):
        # Landing page for unauthenticated users
        st.markdown("""
<h1 style='
    text-align: left;
    font-weight: bold;
    font-size: 48px;
    background: linear-gradient(90deg, #4CAF50, #2196F3);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
'>
📄 Welcome to TalentVector
</h1>
""", unsafe_allow_html=True)
        st.subheader("Your AI-powered hiring assistant")

        st.markdown("""
        ### 🚀 Why Use TalentVector?
        - 🔍 **Intelligent Resume Matching**: Find candidates who truly match your job criteria.
        - ⚡ **Boost Efficiency**: Save hours of manual screening.
        - 📈 **Data-Driven Ranking**: Make fair, unbiased decisions.
        - 🧾 **Track & Compare**: Store ranking history for better long-term hiring strategy.
        """)

        # Advanced section
        st.markdown("### 🛠️ Advanced Features")
        st.markdown("""
        - 🧠 **AI-Powered Resume Parsing**
        - 📊 **Similarity Score Visualizations**
        - 💾 **Exportable Reports**
        - 🗂️ **Job Description Templates**
        - 🔐 **Secure User Profiles**
        """)

        st.markdown("---")

        # Layout for login/register
        col1, col2 = st.columns([1, 1])
        with col1:
            if st.session_state["current_page"] == "login":
                show_login_page()
        with col2:
            if st.session_state["current_page"] == "register":
                show_register_page()
    
    else:
        # Authenticated pages
        if st.session_state["current_page"] == "dashboard":
            show_dashboard()
        elif st.session_state["current_page"] == "profile":
            show_profile_page()

    render_footer()

if __name__ == "__main__":
    main()