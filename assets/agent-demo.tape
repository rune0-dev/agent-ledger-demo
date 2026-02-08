Output "agent-demo.gif"

Set Shell "zsh"
Set FontSize 22
Set Width 1200
Set Height 900
Set Theme "Builtin Solarized Dark"
Set TypingSpeed 55ms

Hide
Type ".venv/bin/python -m examples.agent"
Enter
Sleep 2s
Show
Sleep 4s

Type "charge customer Acme 100k usd"
Enter
Sleep 5s
Type "y"
Enter
Sleep 4s

Type "charge customer Acme 100k usd"
Enter
Sleep 4s

Type "send email to alice@example.com subject hi body hello"
Enter
Sleep 4s

Type "send email to alice@example.com subject hi body hello"
Enter
Sleep 4s

Type "/effects"
Enter
Sleep 3s

Type "/quit"
Enter
Sleep 1s
