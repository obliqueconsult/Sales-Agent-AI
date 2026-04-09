# setup_scripts.py
"""
Initialize sample scripts in database
Run once: python setup_scripts.py
"""

import json
from db import SessionLocal, CallScript, init_db

def setup_scripts():
    """Create sample scripts"""
    init_db()
    db = SessionLocal()
    
    scripts = [
        {
            "script_id": "banking_agent",
            "agent_name": "Banking Assistant",
            "purpose": "Account Inquiry",
            "config": {
                "agent_name": "Banking Assistant",
                "purpose": "Account Inquiry",
                "opening_message": "السلام عليكم، میں آپ کے بینک کی طرف سے کال کر رہا ہوں",
                "conversation_rules": {
                    "balance": "آپ کا موجودہ بیلنس پانچ سو روپے ہے",
                    "transaction": "آپ کے آخری لین دین میں پچاس روپے خرچ ہوئے",
                    "default": "معافی چاہتا ہوں، براہ مہربانی دوبارہ کہیں"
                }
            }
        },
        {
            "script_id": "insurance_campaign",
            "agent_name": "Insurance Agent",
            "purpose": "Policy Inquiry",
            "config": {
                "agent_name": "Insurance Agent",
                "purpose": "Insurance Policy Inquiry",
                "opening_message": "السلام عليكم، ہم آپ کو بہترین انشورنس پروڈکٹ کے بارے میں بتانا چاہتے ہیں",
                "conversation_rules": {
                    "policy": "ہماری بہترین پالیسی صرف دو ہزار روپے فی ماہ میں ہے",
                    "coverage": "ہم کمپریہنسو کور فراہم کرتے ہیں",
                    "default": "براہ مہربانی اپنا سوال دوبارہ کریں"
                }
            }
        },
        {
            "script_id": "support_tier1",
            "agent_name": "Support Agent",
            "purpose": "Customer Support",
            "config": {
                "agent_name": "Customer Support",
                "purpose": "Technical Support",
                "opening_message": "السلام عليكم، کیا میں آپ کی کوئی مدد کر سکتا ہوں؟",
                "conversation_rules": {
                    "issue": "براہ مہربانی اپنا مسئلہ تفصیل سے بتائیں",
                    "help": "ہم آپ کی مکمل مدد کریں گے",
                    "default": "معافی چاہتا ہوں، براہ مہربانی دوبارہ کہیں"
                }
            }
        }
    ]
    
    for script_data in scripts:
        # Check if script already exists
        existing = db.query(CallScript).filter(
            CallScript.script_id == script_data["script_id"]
        ).first()
        
        if not existing:
            script = CallScript(
                script_id=script_data["script_id"],
                agent_name=script_data["agent_name"],
                purpose=script_data["purpose"],
                config=json.dumps(script_data["config"]),
                is_active=True
            )
            db.add(script)
            print(f"✓ Created script: {script_data['script_id']}")
        else:
            print(f"- Script already exists: {script_data['script_id']}")
    
    db.commit()
    db.close()
    print("\n[OK] Scripts setup complete")

if __name__ == "__main__":
    setup_scripts()