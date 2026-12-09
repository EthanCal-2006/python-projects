#Requires AutoHotkey v2.0
#MaxThreadsPerHotkey 2

f12:: {
    static toggled := false
    toggled := !toggled
    
    while toggled {
        Click ; Performs a left click
        Sleep 1000 ; Waits 1000 milliseconds (1 second)
    }
}
