"""Which member of staff sees what, with the sign-in names. What is not here is not allowed."""
OWNER, ADMIN = "headservice", "admin"
AF = ("service", "clientcare", "teamleader", "headservice", "headcompliance", "dpo")  # sign-in of a client
AG = AF  # questions, answers, requests and messages
COMPLAINTS = "complaints"  # sees only what became a complaint
AH = ("teamleader", "headservice", "headcompliance")  # what the AI did, second checks, switches
AJ = ("mlro", "senioraml")
HELPS = ("service",)  # unlocks, starts again and closes, after a call back
LOOKS = ("service",)  # opens what the client sees
CHECKS = ("teamleader",)
SWITCHES_ON = ("headservice",)
TEXTS = ("headservice", "headproduct", "headcompliance")

TABS = (("/", "Home", None), ("/clients", "Help with the portal", AF), ("/questions", "Questions for us", (*AG, COMPLAINTS)), ("/ai", "Done by the AI", AH), ("/texts", "Texts and facts", TEXTS),
        ("/tests", "Tests", (OWNER,)), ("/for-the-mlro", "For the MLRO", AJ))


WHAT = {"/clients": "Unlock a sign-in, start it again or close it", "/questions": "What clients wrote to us and who answers it", "/ai": "Second checks, switches and what was not shown",
        "/texts": "The facts and sentences that a client can read", "/tests": "The clock of the test copy and the practice sets", "/for-the-mlro": "What arrived from another tool and a client must not see"}  # one line for each page, on Home


def tabs(name):
    """The menu of this person. A page that they may not open is not in it."""
    return [(address, title) for address, title, who in TABS if who is None or name in who]
