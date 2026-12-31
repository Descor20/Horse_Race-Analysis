global USER_AGENT
USER_AGENT = None

def set_user_agent(value: str) :
    global USER_AGENT
    if (not (type(value) == str)) : 
        raise ValueError("The value of the USER_AGENT should be a string")
    USER_AGENT = value

def get_user_agent() -> str :
    global USER_AGENT
    return USER_AGENT