import streamlit as st
from dashboard import render_dashboard

def render_login_page():
    st.markdown("""
    <style>
    .login-container {
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        height: 80vh;
    }
    .stButton>button {
        background-color: #4285f4;
        color: white;
        border-radius: 8px;
        padding: 10px 24px;
        font-weight: bold;
    }
    </style>
    """, unsafe_allow_html=True)
    
    st.markdown('<div class="login-container">', unsafe_allow_html=True)
    st.title("IntelliMail AI")
    st.write("Intelligent Workplace Mail Dashboard")
    
    if st.button("Sign in with Google"):
        # Mock authentication
        st.session_state.authenticated = True
        st.session_state.user_info = {"name": "User", "email": "user@example.com"}
        st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)

if __name__ == "__main__":
    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False
        
    if not st.session_state.authenticated:
        render_login_page()
    else:
        render_dashboard()
