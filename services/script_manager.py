# services/script_manager.py - FIXED VERSION
"""
Script Manager - Load and manage conversation scripts
"""

import os
import json
from typing import Dict, Optional

class ScriptManager:
    """Manage conversation scripts from JSON files"""
    
    def __init__(self, scripts_dir: str = "scripts"):
        self.scripts_dir = scripts_dir
        self.scripts_cache = {}
        self._load_scripts()
    
    def _load_scripts(self):
        """Load all scripts from scripts directory"""
        if not os.path.exists(self.scripts_dir):
            print(f"[WARN] Scripts directory not found: {self.scripts_dir}")
            return
        
        for filename in os.listdir(self.scripts_dir):
            if filename.endswith('.json'):
                script_id = filename.replace('.json', '')
                filepath = os.path.join(self.scripts_dir, filename)
                
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        script_data = json.load(f)
                        self.scripts_cache[script_id] = script_data
                        print(f"[OK] Loaded script: {script_id}")
                except Exception as e:
                    print(f"[ERROR] Error loading script {filename}: {e}")
    
    def get_script(self, script_id: str) -> Optional[Dict]:
        """Get script by ID"""
        return self.scripts_cache.get(script_id)
    
    def get_default_script(self) -> Dict:
        """Get default fallback script"""
        return {
            "agent_name": "Banking Agent",
            "opening_message": "Assalam o alaikum! Main aap ki kaise madad kar sakti hoon?",
            "system_prompt": "You are a helpful banking assistant. Respond in Roman Urdu."
        }
    
    def list_scripts(self):
        """List all available scripts"""
        return list(self.scripts_cache.keys())
    
    def reload_scripts(self):
        """Reload all scripts from disk"""
        self.scripts_cache.clear()
        self._load_scripts()