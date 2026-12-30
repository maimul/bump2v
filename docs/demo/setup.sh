# Sourced, hidden, by demo.tape: a throwaway Node project at 1.4.2 with two commits since its
# tag, and a bare remote to push to, all in a new temporary folder. It reads no git config of
# yours and changes nothing outside that folder.
demo_dir=$(mktemp -d)
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL="$demo_dir/gitconfig"
git config --global user.name "Demo"
git config --global user.email "demo@example.com"
git config --global init.defaultBranch main
git init -q --bare "$demo_dir/acme-web.git"
mkdir "$demo_dir/acme-web" && cd "$demo_dir/acme-web" || return
git init -q
git remote add origin ../acme-web.git
printf '{\n  "name": "acme-web",\n  "version": "1.4.2",\n  "private": true\n}\n' > package.json
git add package.json && git commit -qm "feat: first release" && git tag v1.4.2
echo "export const toCsv = (rows) => rows.join(',')" > csv.js
git add csv.js && git commit -qm "feat: export to CSV"
echo "export const retries = 3" > upload.js
git add upload.js && git commit -qm "fix: retry the upload on a 503"
git push -q -u origin main --tags
PS1='$ '
clear
