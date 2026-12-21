# Sends some test complaints into the system so RabbitMQ and the dashboard have data.
# It sends to the validation service (port 8001), not the gateway (port 8000),
# because the gateway only allows 10 requests a minute.
# The complaints still go the normal way: validation -> RabbitMQ -> NLP -> routing -> Redis -> dashboard.
#
# Run it from the project folder:  python3 scripts/send_test_data.py

import json
import time
import urllib.request

url = "http://localhost:8001/validate"

# 3 complaints for each of the 9 departments, and 3 vague ones that should go to human review
complaints = [
    # Credit Reporting
    "There is an account on my credit report that is not mine and the credit bureau will not remove it after my dispute.",
    "Equifax is showing a late payment on my credit report that I never made. I sent proof but they ignored it.",
    "My credit report has the wrong address and an old inquiry I did not authorize. Please correct my credit file.",
    # Debt Collection
    "A debt collector keeps calling me every day about a debt that is not mine.",
    "The collection agency is threatening to sue me and calls my workplace even after I asked them to stop.",
    "I received a collection letter for a medical bill I already paid. The collector will not send validation of the debt.",
    # Mortgage
    "My mortgage servicer keeps misapplying my escrow payments and charged me a late fee I do not owe.",
    "I applied for a loan modification on my home mortgage months ago and the servicer keeps losing my documents.",
    "The bank started foreclosure on my house while my mortgage modification was still being reviewed.",
    # Credit Card
    "My credit card company charged me an annual fee they said would be waived and will not refund it.",
    "I disputed a fraudulent charge on my credit card but the issuer says I am responsible for it.",
    "The interest rate on my credit card went up without any notice and now my minimum payment doubled.",
    # Banking
    "My bank closed my checking account without telling me and is holding my money.",
    "The bank charged me three overdraft fees in one day for small purchases on my debit card.",
    "I deposited a check into my savings account two weeks ago and the bank still has not released the funds.",
    # Student Loans
    "My student loan servicer put my loans into forbearance without asking me and now the interest has grown.",
    "Navient keeps applying my extra student loan payments to interest instead of the principal.",
    "I qualify for public service loan forgiveness but my student loan servicer says my payments do not count.",
    # Consumer & Vehicle Loans
    "The dealership financed my car loan at a much higher rate than we agreed on at the signing.",
    "My auto loan lender repossessed my vehicle even though I was only a few days late on one payment.",
    "The finance company added insurance to my vehicle loan that I never asked for and will not remove it.",
    # Payday & Personal Loans
    "I took a payday loan and the lender keeps taking money from my bank account even after it was paid off.",
    "The online lender charged me over 400 percent interest on a small personal loan and keeps rolling it over.",
    "A title loan company is charging fees that were never in my contract and threatens to take my car.",
    # Money Transfers
    "I sent money with a money transfer app to my family and it never arrived but the company will not refund me.",
    "I was scammed into sending a wire transfer and my bank refuses to help me get the money back.",
    "PayPal froze my account and is holding my money transfer for more than 180 days.",
    # vague ones, these should get a low confidence score
    "I am not happy with the service I received and nobody answers my calls.",
    "They charged me money and I want it back.",
    "Please help me, I have a problem with my account and the company.",
]

print("sending", len(complaints), "complaints to", url)

sent = 0
for text in complaints:
    body = json.dumps({"complaint_text": text}).encode()
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        response = urllib.request.urlopen(request)
        result = json.loads(response.read())
        print(result["status"], result["complaint_id"], text[:50])
        sent = sent + 1
    except Exception as e:
        print("failed:", e, text[:50])
    # small pause so the messages show up as a rate in the RabbitMQ charts
    time.sleep(0.5)

print("done, sent", sent, "of", len(complaints))
print("dashboard: http://localhost:8004   rabbitmq: http://localhost:15672")
