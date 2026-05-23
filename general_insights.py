import streamlit as st
from gemini_api import categorize_emails_with_gemini, summarize_email_with_gemini

def render_general_insights():
    st.header("General Workplace Insights")
    st.write("Transport • ADP Portal • Townhall • Devcon")
    
    # Mock data fetch (in real app, this would be Gmail API)
    mock_emails = [
        {"id": "1", "from": "HR Portal", "subject": "Transport Update: New Shuttle Route", "snippet": "Starting next Monday, the north shuttle will have a new stop at Main Street."},
        {"id": "2", "from": "ADP", "subject": "Your Payslip is Ready", "snippet": "The payslip for the current month is now available on the ADP portal for download."},
        {"id": "3", "from": "Leadership", "subject": "Monthly Townhall Reminder", "snippet": "Join us for our monthly townhall meeting tomorrow at 10 AM in the auditorium."},
        {"id": "5", "from": "DevCon Team", "subject": "DevCon 2026: Call for Speakers", "snippet": "We are now accepting session proposals for our annual developer conference."},
    ]
    
    if st.button("Categorize Mails"):
        with st.spinner("Gemini is analyzing your inbox..."):
            categorized = categorize_emails_with_gemini(mock_emails)
            st.session_state.general_mails = categorized["General"]
            
    if "general_mails" in st.session_state:
        for email in st.session_state.general_mails:
            with st.container(border=True):
                st.subheader(email["subject"])
                st.write(f"From: {email['from']}")
                st.write(email["snippet"])
                
                if st.button(f"Summarize Email", key=f"sum_{email['id']}"):
                    summary = summarize_email_with_gemini(email)
                    st.info(summary)
