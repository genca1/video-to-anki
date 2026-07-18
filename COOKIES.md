# YouTube Cookies for yt-dlp
# Paste your cookies below this line in Netscape HTTP Cookie File format.
# 
# Required cookies for YouTube playlist access:
#
# 1. __Secure-3PSID       - YouTube session authentication
# 2. __Secure-3PAPISID    - YouTube API session
# 3. __Secure-3PSIDCC     - YouTube session management
# 4. SAPISID              - YouTube API identifier
# 5. APISID               - YouTube API identifier
# 6. SSID                 - YouTube session identifier
# 7. HSID                 - YouTube security identifier
# 8. SID                  - YouTube master session ID
# 9. LOGIN_INFO           - YouTube login state
# 10. PREF                - YouTube preferences (needed for playback)
#
# Example format (Netscape):
# .youtube.com	TRUE	/	TRUE	1735689600	__Secure-3PSID	your_value_here
#
# INSTRUCTIONS:
# =============
# 
# Option 1: Use Brave/Chrome extension (recommended)
#   1. Open Brave or Chrome, go to YouTube, log in
#   2. Install "Get cookies.txt LOCALLY" extension
#   3. Click the extension icon → "Export" → save as cookies.txt
#   4. Replace this file with the exported one
#
# Option 2: Firefox
#   Install "cookies.txt" extension, same process
#
# Option 3: Manual (Safari - complex)
#   1. Open Safari Web Inspector (CMD+Option+I)
#   2. Go to Storage tab → Cookies
#   3. Find youtube.com cookies
#   4. Export as Netscape format and paste here
#
# Option 4: yt-dlp command line (auto-detect)
#   The app already tries: yt-dlp --cookies-from-browser brave
#   If you're logged into Brave with YouTube, this works automatically.