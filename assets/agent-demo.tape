Output "assets/agent-demo.gif"

Set Shell "zsh"
Set FontSize 20
Set Width 900
Set Height 640
Set Theme "Builtin Solarized Dark"
Set Framerate 30
Set BorderRadius 12
Set WindowBar "Colorful"
Set WindowBarSize 34
Set TypingSpeed 45ms

Hide
Type ".venv/bin/python -m examples.agent"
Enter
Sleep 1500ms
Show
Sleep 1500ms

Type "charge customer Acme 100k usd"
Enter
Sleep 4500ms
Type "y"
Enter
Sleep 3500ms

Type "charge customer Acme 100k usd"
Enter
Sleep 3500ms

Type "send email to alice@example.com subject hi body hello"
Enter
Sleep 3500ms

Type "send email to alice@example.com subject hi body hello"
Enter
Sleep 3500ms

Type "/effects"
Enter
Sleep 2500ms

Type "/quit"
Enter
Sleep 1s
