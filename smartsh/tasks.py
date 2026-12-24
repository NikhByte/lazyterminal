"""Everyday tasks for `how`: one line each, `ways to ask for it => command :: what it does`.

Data only. Ways to ask are separated by commas. {file}, {folder} and so on are asked for before the
command runs. A line that starts with `linux:` or `mac:` is only offered there.
"""

from __future__ import annotations

TASKS = """
# files
list files, show files in this folder, what is in this folder => ls -lh :: lists the files here with their sizes
show hidden files, list all files => ls -la :: lists every file, hidden ones too
read a file, show a file, open a text file, view file contents => less {file} :: shows the file page by page; press q to leave
print a whole file => cat {file} :: prints the file
show the start of a file, first lines of a file => head -n 20 {file} :: prints the first 20 lines
show the end of a file, last lines of a file => tail -n 20 {file} :: prints the last 20 lines
follow a log file, watch a log, see new lines in a file => tail -f {file} :: keeps printing new lines; Ctrl+C stops it
edit a file, change a text file, write in a file => nano {file} :: opens a simple editor; Ctrl+O saves, Ctrl+X leaves
create a file, make an empty file, new file => touch {file} :: makes an empty file
copy a file, duplicate a file => cp -i {file} {destination} :: copies the file, and asks before overwriting
copy a folder => cp -ri {folder} {destination} :: copies the folder and everything in it
move a file, move a folder => mv -i {file} {destination} :: moves it, and asks before overwriting
rename a file, rename a folder => mv -i {file} {new_name} :: gives it a new name, and asks before overwriting
delete a file, remove a file => rm {file} :: deletes the file
delete a folder, remove a folder with everything in it => rm -r {folder} :: deletes the folder and everything in it
delete an empty folder => rmdir {folder} :: deletes the folder only if it is empty
create a folder, make a directory, new folder => mkdir -p {folder} :: makes the folder
compare two files, difference between files => diff -u {file} {other_file} :: shows the lines that differ
count lines in a file => wc -l {file} :: counts the lines
count words in a file => wc -w {file} :: counts the words
count files in a folder, how many files are here => find . -type f | wc -l :: counts the files here and in every folder below
sort a file, sort lines => sort {file} :: prints the lines in order; the file itself is not changed
remove duplicate lines, unique lines => sort -u {file} :: prints each line once, in order; the file itself is not changed
what type of file is this, file type => file {file} :: says what kind of file it is
make a shortcut to a file, create a link, symbolic link => ln -s {file} {link_name} :: makes a link that points to the file
checksum of a file, verify a download, sha256 => shasum -a 256 {file} :: prints a fingerprint to compare with the one on the website
where am i, which folder am i in, current folder => pwd :: prints the folder you are in
go to a folder, change folder, open a folder => cd {folder} :: goes to the folder
go back, previous folder => cd - :: goes back to the folder you were in before
go up one folder, parent folder => cd .. :: goes to the folder above
go home, home folder => cd ~ :: goes to your home folder
linux: open a file with its app, open a picture, open a pdf => xdg-open {file} :: opens the file in its usual app
mac: open a file with its app, open a picture, open a pdf => open {file} :: opens the file in its usual app
linux: open this folder in the file manager => xdg-open . :: opens this folder in a window
mac: open this folder in finder, open this folder in the file manager => open . :: opens this folder in Finder

# finding
find a file by name, search for a file, where is my file, find all pdf files, find files of one type => find . -iname {name} :: looks here and below; use * for any text, like *.pdf
find text in files, search inside files, which file contains a word => grep -rin {text} . :: shows every line with that text, here and below
find text in one file, search in a file => grep -in {text} {file} :: shows the matching lines with their numbers
find big files, largest files, what files are large => find . -type f -size +100M :: lists files over 100 MB, here and below
find recent files, files changed today, recently changed files => find . -type f -mtime -1 :: lists files changed in the last 24 hours
find old files, files not changed for a year => find . -type f -mtime +365 :: lists files not changed for a year
find duplicate files, find files that are the same => fdupes -r . :: lists files with the same content, here and below
find empty folders => find . -type d -empty :: lists folders with nothing in them
where is a program installed, find a program => which {program} :: prints where the program is
replace text in a file, find and replace => sed 's/{old}/{new}/g' {file} :: prints the file with the text replaced; the file itself is not changed

# archives
unzip a file, extract a zip, open a zip => unzip {file} :: unpacks the zip into this folder
unzip into a folder, extract a zip to another folder => unzip {file} -d {folder} :: unpacks the zip into that folder
see what is in a zip, list a zip => unzip -l {file} :: lists the contents without unpacking
zip a folder, compress a folder, make a zip => zip -r {archive.zip} {folder} :: packs the folder into a zip
zip a file, compress a file => zip {archive.zip} {file} :: packs the file into a zip
extract a tar file, unpack a tar.gz, open a tgz, untar => tar -xvf {file} :: unpacks the archive into this folder
make a tar file, create a tar.gz => tar -czvf {archive.tar.gz} {folder} :: packs the folder into a .tar.gz
see what is in a tar file, list a tar => tar -tvf {file} :: lists the contents without unpacking

# disk and system
how much disk space is left, free disk space, is my disk full, disk usage => df -h :: shows the free space on each disk
size of a folder, how big is a folder => du -sh {folder} :: shows the folder's total size
what is using my disk space, biggest folders, free up disk space => du -sh * | sort -h :: lists the sizes of everything here, biggest last
linux: how much memory is free, ram usage, check memory, show memory => free -h :: shows used and free memory
mac: how much memory is free, ram usage, check memory, show memory => vm_stat :: shows memory use, in pages
what is running, list running programs, show processes => ps aux :: lists every running program
what is slowing my computer, cpu usage, task manager => top :: shows the busiest programs, live; press q to leave
stop a program, kill a program by name, close a frozen app => pkill {program} :: asks the program to stop
kill a process by number, stop a process id => kill {number} :: asks the process to stop
stop the running command, cancel a command, exit a stuck command => :: press Ctrl+C
change my password, new password => passwd :: asks for the old password, then the new one
what is my username, who am i => whoami :: prints your user name
linux: which version of linux do i have, system version, ubuntu version => cat /etc/os-release :: shows the system's name and version
mac: which version of macos do i have, system version => sw_vers :: shows the macOS version
linux: what processor do i have, cpu info => lscpu :: describes the processor
linux: what graphics card do i have, gpu info => lspci | grep -iE 'vga|3d' :: names the graphics card
linux: list usb devices, connected usb => lsusb :: lists what is plugged in
linux: list disks, show drives, find my usb drive => lsblk :: lists disks and where they are mounted
how long has my computer been on, uptime => uptime :: shows how long it has been running
date and time, what time is it => date :: prints the date and time
show a calendar => cal :: shows this month
linux: restart the computer, reboot => sudo reboot :: restarts the computer now
linux: turn off the computer, shut down => sudo shutdown now :: turns the computer off now
mac: restart the computer, reboot => sudo shutdown -r now :: restarts the computer now
mac: turn off the computer, shut down => sudo shutdown -h now :: turns the computer off now
linux: see system logs, system errors => journalctl -p err -b :: shows errors since the computer started; press q to leave
linux: is a service running, service status => systemctl status {service} :: says whether the service runs, with its last lines
linux: restart a service => sudo systemctl restart {service} :: restarts the service
linux: start a service => sudo systemctl start {service} :: starts the service
linux: stop a service => sudo systemctl stop {service} :: stops the service
show environment variables => env :: lists the variables programs can see
set a variable, set an environment variable => export {NAME}={value} :: sets it for this terminal only
clear the screen, clean the terminal => clear :: empties the screen
show my past commands, command history => history :: lists the commands you ran
run a command as administrator, run as root, become admin => sudo {command} :: runs one command as administrator

# permissions
make a file executable, permission denied when running a script => chmod +x {file} :: lets you run the file as a program
run a script, start a shell script => bash {file} :: runs the script
make a file private, only i can read => chmod 600 {file} :: only you can read or change it
see file permissions, who owns a file => ls -l {file} :: shows the owner and who may do what
change the owner of a file, make a file mine => sudo chown {user} {file} :: gives the file to that user

# internet
download a file, save a file from the internet => curl -LO {address} :: downloads it into this folder
is my internet working, test my connection, check internet => ping -c 4 example.com :: sends 4 small messages and shows whether replies come back
is a website up, check a website => curl -sSI {address} :: shows only the site's reply; 200 means it works
linux: what is my ip address, local ip => hostname -I :: prints this computer's address on your network
mac: what is my ip address, local ip => ipconfig getifaddr en0 :: prints this Mac's address on your network
linux: what is using a port, port already in use, which program uses a port => ss -ltnp :: lists open ports and the programs behind them
mac: what is using a port, port already in use, which program uses a port => lsof -nP -iTCP -sTCP:LISTEN :: lists open ports and the programs behind them
linux: list wifi networks, show wifi => nmcli device wifi list :: lists the wifi networks nearby
connect to a server, log in to another computer, ssh to a server => ssh {user@server} :: opens a terminal on that computer
copy a file to a server, upload a file => scp {file} {user@server:folder} :: copies the file over ssh
copy a file from a server => scp {user@server:file} . :: copies the file here over ssh
make an ssh key, create ssh key for github => ssh-keygen -t ed25519 :: makes a key pair; share only the .pub file
share this folder on the network, start a web server here => python3 -m http.server 8000 :: anyone on your network can open it at port 8000 until you press Ctrl+C
look up a domain, dns lookup => nslookup {domain} :: shows the address behind the name
sync two folders, back up a folder => rsync -av {folder} {destination} :: copies only what changed

# installing
apt: install a program, install an app, install software => sudo apt install {package} :: downloads and installs it
apt: remove a program, uninstall an app => sudo apt remove {package} :: removes the program, keeps its settings
apt: update my computer, update all programs, upgrade software => sudo apt update && sudo apt upgrade :: fetches the list of updates, then installs them after asking
apt: search for a program to install => apt search {word} :: lists matching packages
apt: what programs are installed, list installed packages => apt list --installed :: lists every installed package
dnf: install a program, install an app, install software => sudo dnf install {package} :: downloads and installs it
dnf: remove a program, uninstall an app => sudo dnf remove {package} :: removes the program
dnf: update my computer, update all programs, upgrade software => sudo dnf upgrade :: installs all updates, after asking
dnf: search for a program to install => dnf search {word} :: lists matching packages
pacman: install a program, install an app, install software => sudo pacman -S {package} :: downloads and installs it
pacman: remove a program, uninstall an app => sudo pacman -R {package} :: removes the program
pacman: update my computer, update all programs, upgrade software => sudo pacman -Syu :: installs all updates, after asking
brew: install a program, install an app, install software => brew install {package} :: downloads and installs it
brew: remove a program, uninstall an app => brew uninstall {package} :: removes the program
brew: update all programs, upgrade software => brew update && brew upgrade :: fetches the list of updates, then installs them
brew: search for a program to install => brew search {word} :: lists matching packages

# git
start a git repo, make this folder a git project => git init :: starts tracking this folder
download a git repo, clone a repo from github => git clone {address} :: copies the repo into a new folder
what did i change in git, see git changes, git status => git status :: lists changed files
see changed lines in git => git diff :: shows each changed line that is not staged yet
save my changes in git, commit my changes => git add -A && git commit -m {message} :: stages everything here, then saves it with your message
send my commits to github, upload my commits, push => git push :: sends your commits
get the latest changes from github, download commits, pull => git pull :: fetches new commits and adds them to yours
see git history, show past commits => git log --oneline --graph :: one line per commit; press q to leave
create a git branch, new branch => git switch -c {branch} :: makes the branch and moves to it
change git branch, switch branch => git switch {branch} :: moves to that branch
list git branches => git branch -a :: lists local and remote branches
join a git branch, merge a branch => git merge {branch} :: adds that branch's commits to this one
undo the last git commit, uncommit => git reset --soft HEAD~1 :: takes the last commit back, and keeps its changes staged
undo changes to a file in git, discard changes => git restore {file} :: throws away the unstaged changes to that file for good
unstage a file in git, undo git add => git restore --staged {file} :: takes the file out of the next commit, and keeps its changes
put git changes aside, stash changes => git stash :: hides your changes; git stash pop brings them back
fix the last commit message => git commit --amend -m {message} :: replaces the message; avoid it after pushing

# programming
run a python script, start a python file => python3 {file} :: runs the script
create a python environment, make a venv => python3 -m venv .venv :: makes a private place for this project's packages
turn on a python environment, activate venv => source .venv/bin/activate :: uses that environment in this terminal
install a python package, pip install => python3 -m pip install {package} :: installs it into the active environment
install python requirements => python3 -m pip install -r requirements.txt :: installs everything the project lists
install node packages, npm install => npm install :: installs everything in package.json
start a node project => npm start :: runs the project's start script
run a node script, run a javascript file => node {file} :: runs the script
list docker containers, running containers => docker ps :: lists running containers
stop a docker container => docker stop {container} :: stops the container
see docker logs => docker logs -f {container} :: follows the container's output; Ctrl+C stops watching
start docker compose => docker compose up -d :: starts the project's containers in the background
repeat a command every few seconds, watch a command => watch -n 2 {command} :: runs it every 2 seconds; Ctrl+C stops it
convert a video, convert video to mp4, convert audio => ffmpeg -i {file} {newfile.mp4} :: makes a copy in the format of the new name
save output to a file, write command output to a file => {command} > {file} :: writes the output to the file, replacing what was in it
get help for a command, manual page, what does a command do => man {program} :: opens the manual; press q to leave
"""
