import streamlit as st
from general_insights import render_general_insights
from project_insights import render_project_insights

def render_dashboard():
    st.set_page_config(page_title="IntelliMail AI", layout="wide")
    
    # Simple navigation
    if "dash_view" not in st.session_state:
        st.session_state.dash_view = "General"
    
    col1, col2 = st.columns([1, 4])
    
    with col1:
        st.title("IntelliMail")
        if st.button("General View"):
            st.session_state.dash_view = "General"
        if st.button("Project View"):
            st.session_state.dash_view = "Project"
        
        st.divider()
        if st.button("Logout"):
            st.session_state.authenticated = False
            st.rerun()
            
    with col2:
        if st.session_state.dash_view == "General":
            render_general_insights()
        else:
            render_project_insights()

if __name__ == "__main__":
    render_dashboard()
