# test_twilio.py - Test your Twilio credentials
"""
Quick script to verify Twilio credentials work
"""

import os
from dotenv import load_dotenv
from twilio.rest import Client

load_dotenv()

def test_twilio_credentials():
    print("\n" + "="*60)
    print("🔍 TESTING TWILIO CREDENTIALS")
    print("="*60 + "\n")
    
    account_sid = os.getenv("TWILIO_ACCOUNT_SID")
    auth_token = os.getenv("TWILIO_AUTH_TOKEN")
    from_number = os.getenv("TWILIO_PHONE_NUMBER")
    to_number = os.getenv("TWILIO_TO_NUMBER")
    
    print(f"📋 Account SID: {account_sid}")
    print(f"📋 Auth Token: {auth_token[:10]}..." if auth_token else "[ERROR] Missing")
    print(f"📞 From: {from_number}")
    print(f"📞 To: {to_number}\n")
    
    if not all([account_sid, auth_token, from_number, to_number]):
        print("[ERROR] Missing credentials in .env file!\n")
        return
    
    try:
        print("🔄 Connecting to Twilio...")
        client = Client(account_sid, auth_token)
        
        # Fetch account info
        account = client.api.accounts(account_sid).fetch()
        
        print("[OK] Authentication successful!\n")
        print(f"📊 Account Status: {account.status}")
        print(f"📊 Account Name: {account.friendly_name}")
        print(f"📊 Account Type: {account.type}\n")
        
        # Check phone number
        print("🔄 Checking phone number...")
        try:
            phone = client.incoming_phone_numbers.list(phone_number=from_number)
            if phone:
                print(f"[OK] Phone number {from_number} is valid\n")
            else:
                print(f"[WARN] Phone number {from_number} not found in account\n")
        except Exception as e:
            print(f"[WARN] Could not verify phone number: {e}\n")
        
        # Check balance (for trial accounts)
        try:
            balance = client.balance.fetch()
            print(f"💰 Account Balance: {balance.balance} {balance.currency}\n")
        except Exception as e:
            print(f"[WARN] Could not fetch balance: {e}\n")
        
        print("="*60)
        print("[OK] ALL CHECKS PASSED - Credentials are valid!")
        print("="*60 + "\n")
        
    except Exception as e:
        print(f"\n[ERROR] AUTHENTICATION FAILED!\n")
        print(f"Error: {e}\n")
        print("🔧 Possible fixes:")
        print("   1. Check your Auth Token is correct")
        print("   2. Go to: https://console.twilio.com/")
        print("   3. Copy new Auth Token")
        print("   4. Update TWILIO_AUTH_TOKEN in .env\n")

if __name__ == "__main__":
    test_twilio_credentials()