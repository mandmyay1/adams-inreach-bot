SET logfile="C:\Users\adamr\source\repos\mitutoyo.innovation.smarttool\Server\InReachBot.log"
@echo off
@echo Starting Script at %date% %time% >> %logfile%
"C:\Users\adamr\AppData\Local\Programs\Python\Python313\pythonw.exe" "C:\Users\adamr\source\repos\mitutoyo.innovation.smarttool\Server\inreach_weather_bot.py" >> %logfile%
@echo finished at %date% %time% >> %logfile%