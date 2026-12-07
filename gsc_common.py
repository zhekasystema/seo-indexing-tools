import sys, os, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_env, gsc_site
SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]


def session():
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request
    env = load_env()
    info = {"type": "service_account", "client_email": env["GSC_CLIENT_EMAIL"], "client_id": env["GSC_CLIENT_ID"],
            "project_id": env["GSC_PROJECT_ID"], "private_key": env["GSC_PRIVATE_KEY"].replace("\\n", "\n"),
            "token_uri": "https://oauth2.googleapis.com/token"}
    creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    creds.refresh(Request())
    return {"Authorization": "Bearer " + creds.token}


def site():
    return gsc_site()


def site_enc():
    return urllib.parse.quote(gsc_site(), safe="")
