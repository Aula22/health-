"""Every error the community, account and admin API can return, as a stable code.

The browser turns the code into text from frontend/locales/en.json (key `err.<code>`), so wording lives in one
place and can be translated. `message` is only an English fallback for people reading the raw API.
A test checks that every code here has text in the locale file.
"""
from fastapi import HTTPException

ERRORS: dict[str, tuple[int, str]] = {
    # sign-in and accounts
    "not_signed_in": (401, "Please sign in first."),
    "bad_credentials": (401, "The email or password is not correct."),
    "account_locked": (429, "Too many wrong passwords. Please wait a while and try again."),
    "csrf_failed": (403, "Your session could not be checked. Reload the page and try again."),
    "origin_not_allowed": (403, "This request did not come from this website."),
    "email_invalid": (422, "That does not look like an email address."),
    "email_taken": (409, "That email address already has an account."),
    "display_name_invalid": (422, "Display names are 3 to 30 letters, numbers, spaces, dots, dashes or underscores."),
    "display_name_taken": (409, "That display name is already used."),
    "display_name_reserved": (422, "That display name is reserved."),
    "password_too_short": (422, "Passwords need at least 10 characters."),
    "password_too_long": (422, "Passwords can be at most 128 characters."),
    "password_common": (422, "That password is too easy to guess. Choose a longer one that is not a common word."),
    "password_personal": (422, "The password must not contain your email or display name."),
    "terms_not_accepted": (422, "Please accept the terms of use and community guidelines."),
    "wrong_password": (403, "That is not your current password."),
    "email_not_verified": (403, "Please verify your email address first."),
    "email_not_available": (503, "This site is not set up to send email, so that is not available."),
    "token_invalid": (400, "That link is not valid or has expired. Request a new one."),
    "too_many_requests": (429, "You are doing that too often. Please wait and try again."),
    "account_restricted": (403, "Your account is restricted, so you cannot do that right now."),
    "no_change": (422, "Nothing to change."),
    # community
    "not_found": (404, "Not found."),
    "forbidden": (403, "You are not allowed to do that."),
    "category_invalid": (422, "Choose one of the listed categories."),
    "country_invalid": (422, "That country was not found."),
    "title_invalid": (422, "A title needs 5 to 150 characters."),
    "content_invalid": (422, "Please write between 10 and 10000 characters."),
    "comment_invalid": (422, "Please write between 2 and 3000 characters."),
    "needs_confirmation": (409, "Please check the message below and confirm to continue."),
    "nested_too_deep": (422, "Replies can only go three levels deep."),
    "post_closed": (409, "This discussion is not open for new comments."),
    "reaction_invalid": (422, "Unknown reaction."),
    "already_reported": (409, "You have already reported this."),
    "own_content": (422, "You cannot do that to your own content."),
    # moderation and administration
    "reason_required": (422, "Please give a reason (5 to 500 characters)."),
    "action_invalid": (422, "That action is not possible here."),
    "user_not_found": (404, "No such account."),
    "cannot_act_on_self": (403, "You cannot do that to your own account."),
    "cannot_act_on_staff": (403, "Only an administrator can do that to staff accounts."),
    "last_admin": (409, "There must always be at least one administrator."),
    "already_appealed": (409, "You have already appealed that decision."),
    "appeal_not_allowed": (422, "That decision cannot be appealed."),
    "already_decided": (409, "That has already been decided."),
    "request_invalid": (422, "Please check what you entered."),
    "payload_too_large": (413, "That request is too large."),
    "server_error": (500, "Something went wrong on our side. Please try again later."),
}


class ApiError(HTTPException):
    def __init__(self, code: str, status_code: int | None = None, **extra):
        status, message = ERRORS[code]
        detail = {"code": code, "message": message, **extra}
        super().__init__(status_code=status_code or status, detail=detail)
