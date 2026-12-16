import json
import yaml
import os
import timeago
from datetime import datetime, timezone
from github import Auth, Github
from github.GithubException import GithubException
from operator import itemgetter

g = Github(auth=Auth.Token(os.environ['GITHUB_TOKEN']), per_page=100)

ORG = 'eustasy'

now = datetime.now(timezone.utc)


def pull_state(pull):
  # GitHub's own state is only open/closed; split those into the four states
  # shown on github.com.
  if pull.state == 'open':
    return 'draft' if pull.draft else 'open'
  return 'merged' if pull.merged_at else 'closed'


class Repo:
  def __init__(self, repo):
    self.name = repo.name
    self.default_branch = repo.default_branch
    self.branches = []

    try:
      branches = list(repo.get_branches())
    except GithubException as e:
      # Empty repositories have no branches to list (404/409); treat as none.
      print('Branch list failed for {}: {}'.format(repo.name, e))
      return

    # Map each branch to its most recent pull request (any state) by listing
    # PRs per repo rather than asking per branch. Results come newest-first, so
    # the first PR seen for a head ref wins. Only same-repo PRs can have a head
    # branch here; fork PRs (or ones whose fork was deleted) are skipped.
    pulls = {}
    try:
      for pull in repo.get_pulls(state='all', sort='created', direction='desc'):
        if pull.head.repo and pull.head.repo.full_name == repo.full_name:
          pulls.setdefault(pull.head.ref, pull)
    except GithubException as e:
      print('Pull list failed for {}: {}'.format(repo.name, e))

    for branch in branches:
      commit = branch.commit.commit
      date = commit.committer.date if commit.committer else commit.author.date
      is_default = branch.name == self.default_branch

      # How far the branch has diverged from the default branch. ahead_by == 0
      # means everything on it is already in the default branch.
      ahead_by = None
      behind_by = None
      if not is_default:
        try:
          comparison = repo.compare(self.default_branch, branch.name)
          ahead_by = comparison.ahead_by
          behind_by = comparison.behind_by
        except GithubException as e:
          print('Compare failed for {}:{}: {}'.format(repo.name, branch.name, e))

      pull = pulls.get(branch.name)
      self.branches.append({
        'name': branch.name,
        'is_default': is_default,
        'protected': branch.protected,
        'sha': branch.commit.sha,
        'author': commit.author.name if commit.author else None,
        'message': commit.message.split('\n', 1)[0],
        'last_commit': date.isoformat(),
        'timeago': timeago.format(date, now),
        'ahead_by': ahead_by,
        'behind_by': behind_by,
        'pull_number': pull.number if pull else None,
        'pull_url': pull.html_url if pull else None,
        'pull_state': pull_state(pull) if pull else None,
      })

    # Default branch first, then the rest by name.
    self.branches.sort(key=lambda b: (not b['is_default'], b['name']))


org = g.get_organization(ORG)

repos = []
for repo in org.get_repos():
  # Skip archived repositories
  if repo.archived is False:
    print('Processing {}...'.format(repo.name))
    repos.append(Repo(repo))

output = []
for repo in repos:
  output.append({
    'name': repo.name,
    'default_branch': repo.default_branch,
    'branches': repo.branches,
  })

output = sorted(output, key=itemgetter('name'))

with open('_data/branches.yml', 'w', encoding='utf-8') as file:
  print('Saving as YML')
  yaml.dump(output, file, allow_unicode=True)

with open('_data/branches.json', 'w', encoding='utf-8') as file:
  print('Saving as JSON')
  json.dump(output, file, indent=2, ensure_ascii=False)
