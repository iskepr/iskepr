import base64
import datetime
import hashlib
import io
import os
import time
from collections import Counter
from xml.sax.saxutils import escape
from PIL import Image, ImageEnhance, ImageOps
import requests

# ==============================================================================
# 1. إعدادات المستخدم (البيانات اللي مش بتيجي من GitHub API)
# ==============================================================================
GITHUB_PROFILE_URL = 'https://github.com/iskepr'

BIRTHDAY = datetime.datetime(1907, 9, 9)  # (السنة، الشهر، اليوم)
OS_INFO = 'CachyOS Linux (Hyprland)'
SHELL_INFO = 'fish'
ROLE_INFO = 'Flutter & Full-Stack Developer'
IDE_INFO = 'VS Code, Antigravity'
REAL_LANGUAGES = 'Arabic, English'
HOBBIES_SOFTWARE = 'Open Source, Linux Ricing'
HOBBIES_HARDWARE = 'Android Modding, PC Tinkering'

# بيانات اختيارية (لو سيبتها فاضية '' السكربت هيجيبها تلقائياً من حسابك ومستودعاتك)
CUSTOM_HOST = ''
CUSTOM_PROGRAMMING_LANGS = ''
CUSTOM_COMPUTER_LANGS = ''
CUSTOM_EMAIL = 'contact@skepr.me'
CUSTOM_WEBSITE = 'skepr.me'
EXTRA_CONTACTS = {
    'LinkedIn': 'in/skepr',
}

# إعدادات الملفات والكاش
DARK_SVG = 'dark_mode.svg'
LIGHT_SVG = 'light_mode.svg'
CACHE_DIR = 'cache'
COMMENT_SIZE = 7
# ==============================================================================

MARKUP_AND_CONFIG_LANGS = {
    'HTML', 'CSS', 'SCSS', 'Sass', 'Less', 'JSON', 'YAML', 'XML', 'Markdown',
    'TeX', 'LaTeX', 'CMake', 'Makefile', 'Dockerfile', 'Shell', 'PowerShell',
    'Batchfile', 'INI', 'TOML', 'SVG',
}

ACCESS_TOKEN = os.environ.get('ACCESS_TOKEN', '')
FALLBACK_TOKEN = os.environ.get('FALLBACK_TOKEN', '')


def auth_headers(token):
    return {'authorization': f'Bearer {token}'} if token else {}


def post_graphql(query, variables=None):
    global ACCESS_TOKEN
    request = requests.post(
        'https://api.github.com/graphql',
        json={'query': query, 'variables': variables or {}},
        headers=auth_headers(ACCESS_TOKEN),
        timeout=30,
    )
    if request.status_code == 401 and FALLBACK_TOKEN and FALLBACK_TOKEN != ACCESS_TOKEN:
        # ACCESS_TOKEN مفقود أو منتهي: كمّل بتوكن الأكشن (بيانات عامة بس) بدل ما البناء يقع
        log('   [!] ACCESS_TOKEN rejected (401), falling back to the Actions token (public data only).')
        ACCESS_TOKEN = FALLBACK_TOKEN
        request = requests.post(
            'https://api.github.com/graphql',
            json={'query': query, 'variables': variables or {}},
            headers=auth_headers(ACCESS_TOKEN),
            timeout=30,
        )
    return request
QUERY_COUNT = {
    'user_getter': 0,
    'follower_getter': 0,
    'graph_repos_stars': 0,
    'recursive_loc': 0,
    'loc_query': 0,
    'contributions': 0,
}


def log(msg):
    print(msg, flush=True)


def resolve_username():
    if GITHUB_PROFILE_URL.strip():
        return GITHUB_PROFILE_URL.strip().rstrip('/').split('/')[-1]
    env_user = os.environ.get('USER_NAME', '').strip()
    return env_user if env_user else None


USER_NAME = resolve_username()
OWNER_ID = None
IS_VIEWER = False


def daily_readme(birthday):
    today = datetime.date.today()
    years = today.year - birthday.year
    months = today.month - birthday.month
    days = today.day - birthday.day
    if days < 0:
        months -= 1
        days += (today.replace(day=1) - datetime.timedelta(days=1)).day
    if months < 0:
        years -= 1
        months += 12
    return '{} {}, {} {}, {} {}{}'.format(
        years, 'year' + ('s' if years != 1 else ''),
        months, 'month' + ('s' if months != 1 else ''),
        days, 'day' + ('s' if days != 1 else ''),
        ' 🎂' if (months == 0 and days == 0) else '',
    )


def query_count(funct_id):
    QUERY_COUNT[funct_id] += 1


def simple_request(func_name, query, variables=None):
    request = post_graphql(query, variables)
    if request.status_code == 200:
        data = request.json()
        if 'errors' in data:
            if not data.get('data'):
                raise Exception(func_name, 'GraphQL error:', data['errors'])
            log(f"   [!] Warning in {func_name}: {data['errors'][0].get('message')}")
        return request
    raise Exception(func_name, 'has failed with', request.status_code, request.text, QUERY_COUNT)


def user_getter(username=None):
    query_count('user_getter')
    user_fields = '''
        login
        id
        name
        createdAt
        avatarUrl(size: 400)
        company
        location
        email
        websiteUrl
        twitterUsername
        socialAccounts(first: 5) {
            nodes {
                provider
                displayName
                url
            }
        }
    '''
    viewer_req = simple_request(user_getter.__name__, f'query{{ viewer {{ {user_fields} }} }}')
    viewer_data = viewer_req.json()['data']['viewer']

    if not username or username.lower() == viewer_data['login'].lower():
        return viewer_data, True

    query = f'query($login: String!){{ user(login: $login) {{ {user_fields} }} }}'
    req = simple_request(user_getter.__name__, query, {'login': username})
    return req.json()['data']['user'], False


def follower_getter(username):
    query_count('follower_getter')
    root_field = 'viewer' if IS_VIEWER else 'user(login: $login)'
    var_decl = '' if IS_VIEWER else '($login: String!)'
    query = f'query{var_decl}{{ {root_field} {{ followers {{ totalCount }} }} }}'
    variables = None if IS_VIEWER else {'login': username}
    request = simple_request(follower_getter.__name__, query, variables)
    key = 'viewer' if IS_VIEWER else 'user'
    return int(request.json()['data'][key]['followers']['totalCount'])


def graph_repos_stars(count_type, owner_affiliation, cursor=None, total_stars=0):
    query_count('graph_repos_stars')
    root_field = 'viewer' if IS_VIEWER else 'user(login: $login)'
    var_decl = '($owner_affiliation: [RepositoryAffiliation], $cursor: String)' if IS_VIEWER else '($owner_affiliation: [RepositoryAffiliation], $login: String!, $cursor: String)'
    query = f'''
    query {var_decl} {{
        {root_field} {{
            repositories(first: 100, after: $cursor, ownerAffiliations: $owner_affiliation) {{
                totalCount
                edges {{
                    node {{
                        ... on Repository {{
                            stargazerCount
                        }}
                    }}
                }}
                pageInfo {{
                    endCursor
                    hasNextPage
                }}
            }}
        }}
    }}'''
    variables = {'owner_affiliation': owner_affiliation, 'cursor': cursor}
    if not IS_VIEWER:
        variables['login'] = USER_NAME

    request = simple_request(graph_repos_stars.__name__, query, variables)
    key = 'viewer' if IS_VIEWER else 'user'
    repos = request.json()['data'][key]['repositories']

    if count_type == 'repos':
        return repos['totalCount']
    elif count_type == 'stars':
        total_stars += sum((edge['node'].get('stargazerCount') or 0) for edge in repos['edges'] if edge.get('node'))
        if repos['pageInfo']['hasNextPage']:
            return graph_repos_stars(count_type, owner_affiliation, repos['pageInfo']['endCursor'], total_stars)
        return total_stars


def fetch_contributions_and_streaks(created_at_iso):
    created_dt = datetime.datetime.strptime(created_at_iso[:10], '%Y-%m-%d').date()
    today = datetime.date.today()

    total_contributions = 0
    days_map = {}

    root_field = 'viewer' if IS_VIEWER else 'user(login: $login)'
    var_decl = '($from: DateTime!, $to: DateTime!)' if IS_VIEWER else '($from: DateTime!, $to: DateTime!, $login: String!)'
    query = f'''
    query {var_decl} {{
        {root_field} {{
            contributionsCollection(from: $from, to: $to) {{
                contributionCalendar {{
                    totalContributions
                    weeks {{
                        contributionDays {{
                            date
                            contributionCount
                        }}
                    }}
                }}
            }}
        }}
    }}'''

    cur_start = created_dt
    while cur_start <= today:
        cur_end = min(datetime.date(cur_start.year, 12, 31), today)
        query_count('contributions')
        variables = {
            'from': f'{cur_start.isoformat()}T00:00:00Z',
            'to': f'{cur_end.isoformat()}T23:59:59Z',
        }
        if not IS_VIEWER:
            variables['login'] = USER_NAME

        req = simple_request('contributions', query, variables)
        key = 'viewer' if IS_VIEWER else 'user'
        cal = req.json()['data'][key]['contributionsCollection']['contributionCalendar']
        total_contributions += int(cal['totalContributions'])

        for week in cal['weeks']:
            for day in week['contributionDays']:
                d_str = day['date']
                if created_dt.isoformat() <= d_str <= today.isoformat():
                    days_map[d_str] = day['contributionCount']

        cur_start = datetime.date(cur_start.year + 1, 1, 1)

    sorted_days = sorted(days_map.items())

    longest_streak = 0
    longest_start = None
    longest_end = None
    cur_len = 0
    cur_s = None

    for d_str, count in sorted_days:
        if count > 0:
            if cur_len == 0:
                cur_s = d_str
            cur_len += 1
            if cur_len >= longest_streak:
                longest_streak = cur_len
                longest_start = cur_s
                longest_end = d_str
        else:
            cur_len = 0
            cur_s = None

    current_streak = 0
    curr_start = None
    curr_end = None
    if sorted_days:
        idx = len(sorted_days) - 1
        if sorted_days[idx][1] == 0 and idx > 0:
            idx -= 1
        while idx >= 0 and sorted_days[idx][1] > 0:
            if curr_end is None:
                curr_end = sorted_days[idx][0]
            curr_start = sorted_days[idx][0]
            current_streak += 1
            idx -= 1

    def fmt_range(s, e):
        if not s or not e:
            return ''
        ds = datetime.datetime.strptime(s, '%Y-%m-%d').strftime('%b %-d' if os.name != 'nt' else '%b %#d')
        de = datetime.datetime.strptime(e, '%Y-%m-%d').strftime('%b %-d' if os.name != 'nt' else '%b %#d')
        return ds if ds == de else f'{ds} - {de}'

    return {
        'total_contributions': total_contributions,
        'current_streak': current_streak,
        'current_range': fmt_range(curr_start, curr_end),
        'longest_streak': longest_streak,
        'longest_range': fmt_range(longest_start, longest_end),
    }


def get_cache_filename():
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, hashlib.sha256(USER_NAME.encode('utf-8')).hexdigest() + '.txt')


def force_close_file(data, cache_comment):
    filename = get_cache_filename()
    with open(filename, 'w') as f:
        f.writelines(cache_comment)
        f.writelines(data)
    log(f'   [!] Error occurred. Saved partial cache to: {filename}')


def recursive_loc(owner, repo_name, data, cache_comment, addition_total=0, deletion_total=0, my_commits=0, cursor=None, page=1):
    query_count('recursive_loc')
    if page > 1:
        log(f'       ... fetching commits page {page} for {owner}/{repo_name}')
    query = '''
    query ($repo_name: String!, $owner: String!, $author_id: ID!, $cursor: String) {
        repository(name: $repo_name, owner: $owner) {
            defaultBranchRef {
                target {
                    ... on Commit {
                        history(first: 100, after: $cursor, author: {id: $author_id}) {
                            totalCount
                            edges {
                                node {
                                    deletions
                                    additions
                                }
                            }
                            pageInfo {
                                endCursor
                                hasNextPage
                            }
                        }
                    }
                }
            }
        }
    }'''
    variables = {
        'repo_name': repo_name,
        'owner': owner,
        'author_id': OWNER_ID['id'],
        'cursor': cursor,
    }
    request = post_graphql(query, variables)
    if request.status_code == 200:
        branch_ref = request.json()['data']['repository']['defaultBranchRef']
        if branch_ref is not None:
            return loc_counter_one_repo(
                owner, repo_name, data, cache_comment,
                branch_ref['target']['history'],
                addition_total, deletion_total, my_commits, page,
            )
        return 0, 0, 0
    force_close_file(data, cache_comment)
    if request.status_code == 403:
        raise Exception("Too many requests in a short amount of time! Hit GitHub anti-abuse limit.")
    raise Exception('recursive_loc() has failed with', request.status_code, request.text, QUERY_COUNT)


def loc_counter_one_repo(owner, repo_name, data, cache_comment, history, addition_total, deletion_total, my_commits, page=1):
    for node in history['edges']:
        my_commits += 1
        addition_total += node['node']['additions']
        deletion_total += node['node']['deletions']

    if history['edges'] == [] or not history['pageInfo']['hasNextPage']:
        return addition_total, deletion_total, my_commits
    return recursive_loc(
        owner, repo_name, data, cache_comment,
        addition_total, deletion_total, my_commits,
        history['pageInfo']['endCursor'], page + 1,
    )


def loc_query(owner_affiliation, comment_size=0, force_cache=False, cursor=None, edges=None, page=1):
    if edges is None:
        edges = []
    query_count('loc_query')
    log(f'   Fetching repositories list (page {page})...')
    root_field = 'viewer' if IS_VIEWER else 'user(login: $login)'
    var_decl = '($owner_affiliation: [RepositoryAffiliation], $cursor: String)' if IS_VIEWER else '($owner_affiliation: [RepositoryAffiliation], $login: String!, $cursor: String)'
    query = f'''
    query {var_decl} {{
        {root_field} {{
            repositories(first: 60, after: $cursor, ownerAffiliations: $owner_affiliation) {{
                edges {{
                    node {{
                        ... on Repository {{
                            nameWithOwner
                            isPrivate
                            languages(first: 10, orderBy: {{field: SIZE, direction: DESC}}) {{
                                edges {{
                                    size
                                    node {{
                                        name
                                    }}
                                }}
                            }}
                            defaultBranchRef {{
                                target {{
                                    ... on Commit {{
                                        history {{
                                            totalCount
                                        }}
                                    }}
                                }}
                            }}
                        }}
                    }}
                }}
                pageInfo {{
                    endCursor
                    hasNextPage
                }}
            }}
        }}
    }}'''
    variables = {'owner_affiliation': owner_affiliation, 'cursor': cursor}
    if not IS_VIEWER:
        variables['login'] = USER_NAME

    request = simple_request(loc_query.__name__, query, variables)
    key = 'viewer' if IS_VIEWER else 'user'
    repos = request.json()['data'][key]['repositories']
    all_edges = edges + repos['edges']
    if repos['pageInfo']['hasNextPage']:
        return loc_query(owner_affiliation, comment_size, force_cache, repos['pageInfo']['endCursor'], all_edges, page + 1)

    private_count = sum(1 for e in all_edges if e['node'].get('isPrivate'))
    public_count = len(all_edges) - private_count
    log(f'   Total repositories visible to token: {len(all_edges)} (Public: {public_count}, Private: {private_count})')

    loc_stats, repo_commit_ratios = cache_builder(all_edges, comment_size, force_cache)

    # حساب اللغات بناءً على نسبة مساهمتك الفعلية في كل ريبو (my_commits / total_commits)
    prog_counter = Counter()
    comp_counter = Counter()
    for edge in all_edges:
        r_name = edge['node']['nameWithOwner']
        ratio = repo_commit_ratios.get(r_name, 0.0)
        if ratio <= 0:
            continue
        for lang_edge in (edge['node'].get('languages') or {}).get('edges', []):
            lname = lang_edge['node']['name']
            weighted_size = lang_edge['size'] * ratio
            if lname in MARKUP_AND_CONFIG_LANGS:
                comp_counter[lname] += weighted_size
            else:
                prog_counter[lname] += weighted_size

    top_prog_langs = ', '.join(lang for lang, _ in prog_counter.most_common(3))
    top_comp_langs = ', '.join(lang for lang, _ in comp_counter.most_common(3))
    return loc_stats, top_prog_langs, top_comp_langs


def cache_builder(edges, comment_size, force_cache):
    filename = get_cache_filename()
    try:
        with open(filename, 'r') as f:
            lines = f.readlines()
    except FileNotFoundError:
        log(f'   Cache file not found. Creating new cache at {filename}')
        lines = []

    cache_comment = (lines[:comment_size] + ['This line is a comment block.\n'] * comment_size)[:comment_size]

    # الكاش مربوط بهاش الريبو مش بترتيبه، فإضافة ريبو جديد ما تمسحش كاش الباقيين
    cached_by_hash = {}
    if not force_cache:
        for line in lines[comment_size:]:
            parts = line.split()
            if len(parts) == 5 and all(part.lstrip('-').isdigit() for part in parts[1:]):
                cached_by_hash[parts[0]] = line if line.endswith('\n') else line + '\n'

    total_repos = len(edges)
    updated_count = 0
    repo_commit_ratios = {}
    data = []

    for index, edge in enumerate(edges):
        repo_name_full = edge['node']['nameWithOwner']
        repo_hash = hashlib.sha256(repo_name_full.encode('utf-8')).hexdigest()
        try:
            total_commits = edge['node']['defaultBranchRef']['target']['history']['totalCount']
        except (TypeError, KeyError):
            total_commits = 0

        cached_line = cached_by_hash.get(repo_hash)
        if cached_line and int(cached_line.split()[1]) == total_commits:
            line = cached_line
        elif total_commits == 0:
            line = f"{repo_hash} 0 0 0 0\n"
        else:
            updated_count += 1
            log(f'   [{index + 1}/{total_repos}] Scanning {repo_name_full} ({total_commits} commits)...')
            owner, repo_name = repo_name_full.split('/')
            loc = recursive_loc(owner, repo_name, data, cache_comment)
            line = f"{repo_hash} {total_commits} {loc[2]} {loc[0]} {loc[1]}\n"

        data.append(line)
        parts = line.split()
        repo_commit_ratios[repo_name_full] = (int(parts[2]) / total_commits) if total_commits > 0 else 0.0

    log(f'   LOC scan finished: {updated_count} repo(s) scanned, {total_repos - updated_count} repo(s) loaded from cache.')
    with open(filename, 'w') as f:
        f.writelines(cache_comment)
        f.writelines(data)

    loc_add = sum(int(line.split()[3]) for line in data)
    loc_del = sum(int(line.split()[4]) for line in data)
    return [loc_add, loc_del, loc_add - loc_del, updated_count == 0], repo_commit_ratios


def fetch_avatar_bytes(avatar_url):
    response = requests.get(avatar_url, timeout=30)
    response.raise_for_status()
    return response.content


def avatar_to_ascii_tspans(avatar_bytes, dark_mode=True, width=60, height=48):
    """يحول صورة البروفايل لـ ASCII Art بدقة عالية تناسب خط 9.5px"""
    img = Image.open(io.BytesIO(avatar_bytes)).convert('L')
    img = ImageOps.autocontrast(img, cutoff=2)
    img = ImageEnhance.Contrast(img).enhance(1.3)
    img = img.resize((width, height), Image.Resampling.LANCZOS)

    chars = "   .:-=+*#%@" if dark_mode else "@%#*+=-:.   "
    pixels = list(img.getdata())

    tspans = []
    for row in range(height):
        row_pixels = pixels[row * width:(row + 1) * width]
        line = ''.join(chars[p * (len(chars) - 1) // 255] for p in row_pixels)
        y = 30 + (row * 10.5)
        tspans.append(f'<tspan x="20" y="{y:.1f}">{escape(line)}</tspan>')
    return '\n'.join(tspans)


def dots_for(left_len, right_len, total_width=60):
    just_len = max(2, total_width - left_len - right_len)
    if just_len == 2:
        return ' . '
    return ' ' + ('.' * just_len) + ' '


def make_kv_tspan(y, key_parts, value, total_width=60):
    key_xml = '.'.join(f'<tspan class="key">{escape(part)}</tspan>' for part in key_parts)
    key_text = '.'.join(key_parts)
    left_len = 2 + len(key_text) + 1
    val_str = str(value)
    max_val_len = total_width - left_len - 4
    if len(val_str) > max_val_len:
        val_str = val_str[:max_val_len - 1].rstrip() + '…'
    dots = dots_for(left_len, len(val_str), total_width)
    return (
        f'<tspan x="390" y="{y}" class="cc">. </tspan>'
        f'{key_xml}:'
        f'<tspan class="cc">{dots}</tspan>'
        f'<tspan class="value">{escape(val_str)}</tspan>'
    )


def make_section_header(y, title, total_width=60):
    prefix = f'- {title} '
    dashes = '—' * max(2, total_width - len(prefix))
    return f'<tspan x="390" y="{y}">{escape(prefix)}{dashes}</tspan>'


def build_contact_items(user_info):
    items = []
    email = CUSTOM_EMAIL or user_info.get('email')
    website = CUSTOM_WEBSITE or user_info.get('websiteUrl')
    twitter = user_info.get('twitterUsername')
    location = user_info.get('location')

    if email:
        items.append((['Email'], email))
    if website:
        items.append((['Website'], website.replace('https://', '').replace('http://', '').rstrip('/')))
    if twitter:
        items.append((['Twitter'], f'@{twitter}'))

    for acc in (user_info.get('socialAccounts') or {}).get('nodes', []):
        provider = acc.get('provider', 'Social').title()
        display = acc.get('displayName') or acc.get('url', '').rstrip('/').split('/')[-1]
        if display:
            items.append(([provider], display))

    for k, v in EXTRA_CONTACTS.items():
        if v:
            items.append(([k], v))

    if location:
        items.append((['Location'], location))

    return items[:5]


def generate_svg(filename, theme, dark_mode, user_info, avatar_bytes, prog_langs, comp_langs, stats, streak_info):
    host_val = CUSTOM_HOST or (user_info.get('company') or '').lstrip('@').strip() or 'GitHub'
    p_langs = CUSTOM_PROGRAMMING_LANGS or prog_langs or 'N/A'
    c_langs = CUSTOM_COMPUTER_LANGS or comp_langs or 'N/A'

    header_title = f"{user_info['login']}@github"
    header_dashes = '—' * max(2, 60 - len(header_title) - 1)

    lines = [
        f'<tspan x="390" y="30">{escape(header_title)} {header_dashes}</tspan>',
        make_kv_tspan(50, ['OS'], OS_INFO),
        make_kv_tspan(70, ['Shell'], SHELL_INFO),
        make_kv_tspan(90, ['Host'], host_val),
        make_kv_tspan(110, ['Role'], ROLE_INFO),
        make_kv_tspan(130, ['IDE'], IDE_INFO),
        '<tspan x="390" y="150" class="cc">. </tspan>',
        make_kv_tspan(170, ['Languages', 'Programming'], p_langs),
        make_kv_tspan(190, ['Languages', 'Computer'], c_langs),
        make_kv_tspan(210, ['Languages', 'Real'], REAL_LANGUAGES),
        '<tspan x="390" y="230" class="cc">. </tspan>',
        make_kv_tspan(250, ['Hobbies', 'Software'], HOBBIES_SOFTWARE),
        make_kv_tspan(270, ['Hobbies', 'Hardware'], HOBBIES_HARDWARE),
        make_kv_tspan(290, ['Uptime'], daily_readme(BIRTHDAY)),
    ]

    contact_items = build_contact_items(user_info)
    if contact_items:
        lines.append(make_section_header(310, 'Contact'))
        for idx, (k_parts, val) in enumerate(contact_items):
            lines.append(make_kv_tspan(330 + (idx * 20), k_parts, val))

    repos = f"{stats['repos']:,}"
    contrib = f"{stats['contrib']:,}"
    stars = f"{stats['stars']:,}"
    contributions = f"{streak_info['total_contributions']:,}"
    followers = f"{stats['followers']:,}"
    loc_total = f"{stats['loc_total']:,}"
    loc_add = f"{stats['loc_add']:,}"
    loc_del = f"{stats['loc_del']:,}"

    cur_s = f"{streak_info['current_streak']}d"
    if streak_info['current_range']:
        cur_s += f" ({streak_info['current_range']})"
    long_s = f"{streak_info['longest_streak']}d"
    if streak_info['longest_range']:
        long_s += f" ({streak_info['longest_range']})"

    repo_left = f". Repos: .. {repos} {{Contributed: {contrib}}} | Stars: "
    repo_dots = dots_for(len(repo_left) - 2, len(stars) + 2, 60)
    contrib_dots = '.' * max(2, 18 - len(contributions))
    follower_dots = '.' * max(2, 18 - len(followers))
    loc_left = ". Lines of Code on GitHub: "
    loc_right = f"{loc_total} ( {loc_add}++, {loc_del}-- )"
    loc_dots = dots_for(len(loc_left), len(loc_right), 60)

    lines.extend([
        make_section_header(450, 'GitHub Stats'),
        (
            f'<tspan x="390" y="470" class="cc">. </tspan>'
            f'<tspan class="key">Repos</tspan>:<tspan class="cc"> .. </tspan>'
            f'<tspan class="value">{repos}</tspan> '
            f'{{<tspan class="key">Contributed</tspan>: <tspan class="value">{contrib}</tspan>}} | '
            f'<tspan class="key">Stars</tspan>:<tspan class="cc">{repo_dots}</tspan>'
            f'<tspan class="value">{stars}</tspan>'
        ),
        (
            f'<tspan x="390" y="490" class="cc">. </tspan>'
            f'<tspan class="key">Contributions</tspan>:<tspan class="cc"> {contrib_dots} </tspan>'
            f'<tspan class="value">{contributions}</tspan> | '
            f'<tspan class="key">Followers</tspan>:<tspan class="cc"> {follower_dots} </tspan>'
            f'<tspan class="value">{followers}</tspan>'
        ),
        (
            f'<tspan x="390" y="510" class="cc">. </tspan>'
            f'<tspan class="key">Streak</tspan>:<tspan class="cc"> .. </tspan>'
            f'<tspan class="addColor">{escape(cur_s)}</tspan> | '
            f'<tspan class="key">Best</tspan>: '
            f'<tspan class="value">{escape(long_s)}</tspan>'
        ),
        (
            f'<tspan x="390" y="530" class="cc">. </tspan>'
            f'<tspan class="key">Lines of Code on GitHub</tspan>:<tspan class="cc">{loc_dots}</tspan>'
            f'<tspan class="value">{loc_total}</tspan> '
            f'( <tspan class="addColor">{loc_add}++</tspan>, '
            f'<tspan class="delColor">{loc_del}--</tspan> )'
        ),
    ])

    ascii_art = avatar_to_ascii_tspans(avatar_bytes, dark_mode=dark_mode)
    svg_content = f"""<?xml version='1.0' encoding='UTF-8'?>
<svg xmlns="http://www.w3.org/2000/svg" font-family="'DejaVu Sans Mono','Liberation Mono','Courier New',Consolas,monospace" width="1000px" height="555px" font-size="15px">
<style>
.key {{fill: {theme['key']};}}
.value {{fill: {theme['value']};}}
.addColor {{fill: {theme['add']};}}
.delColor {{fill: {theme['del']};}}
.cc {{fill: {theme['cc']};}}
.ascii {{font-size: 9.5px;}}
text, tspan {{white-space: pre;}}
</style>
<rect width="1000px" height="555px" fill="{theme['bg']}" rx="15"/>
<text x="20" y="30" fill="{theme['text']}" class="ascii">
{ascii_art}
</text>
<text x="390" y="30" fill="{theme['text']}">
{chr(10).join(lines)}
</text>
</svg>
"""
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(svg_content)


def perf_counter(funct, *args):
    start = time.perf_counter()
    funct_return = funct(*args)
    return funct_return, time.perf_counter() - start


if __name__ == '__main__':
    total_start = time.perf_counter()

    DARK_THEME = {
        'bg': '#161b22', 'text': '#c9d1d9', 'key': '#ffa657',
        'value': '#a5d6ff', 'add': '#3fb950', 'del': '#f85149', 'cc': '#616e7f',
    }
    LIGHT_THEME = {
        'bg': '#f6f8fa', 'text': '#24292f', 'key': '#953800',
        'value': '#0a3069', 'add': '#1a7f37', 'del': '#cf222e', 'cc': '#6e7781',
    }

    log('[1/6] Fetching user profile from GitHub API...')
    (user_info, IS_VIEWER), user_time = perf_counter(user_getter, USER_NAME)
    USER_NAME = user_info['login']
    OWNER_ID = {'id': user_info['id']}
    log(f'   -> Authenticated as @{USER_NAME} (is_viewer={IS_VIEWER}, took {user_time:.2f}s)')

    log('[2/6] Downloading profile avatar for ASCII conversion...')
    avatar_bytes, avatar_time = perf_counter(fetch_avatar_bytes, user_info['avatarUrl'])
    log(f'   -> Avatar downloaded (took {avatar_time:.2f}s)')

    log('[3/6] Fetching repositories, languages, and Lines of Code (LOC)...')
    (total_loc, prog_langs, comp_langs), loc_time = perf_counter(
        loc_query, ['OWNER', 'COLLABORATOR', 'ORGANIZATION_MEMBER'], COMMENT_SIZE
    )
    log(f'   -> Programming: {prog_langs or "None"} | Computer: {comp_langs or "None"} (took {loc_time:.2f}s)')

    log('[4/6] Fetching full contributions history, streaks, stars, repos & followers...')
    streak_info, _ = perf_counter(fetch_contributions_and_streaks, user_info['createdAt'])
    star_data, _ = perf_counter(graph_repos_stars, 'stars', ['OWNER'])
    repo_data, _ = perf_counter(graph_repos_stars, 'repos', ['OWNER'])
    contrib_data, _ = perf_counter(graph_repos_stars, 'repos', ['OWNER', 'COLLABORATOR', 'ORGANIZATION_MEMBER'])
    follower_data, _ = perf_counter(follower_getter, USER_NAME)
    log(f"   -> Repos: {repo_data}, Contributed: {contrib_data}, Stars: {star_data}, Contributions: {streak_info['total_contributions']}, Streak: {streak_info['current_streak']}d (Best: {streak_info['longest_streak']}d)")

    stats = {
        'repos': repo_data,
        'contrib': contrib_data,
        'stars': star_data,
        'followers': follower_data,
        'loc_add': total_loc[0],
        'loc_del': total_loc[1],
        'loc_total': total_loc[2],
    }

    log(f'[5/6] Generating {DARK_SVG}...')
    generate_svg(DARK_SVG, DARK_THEME, True, user_info, avatar_bytes, prog_langs, comp_langs, stats, streak_info)

    log(f'[6/6] Generating {LIGHT_SVG}...')
    generate_svg(LIGHT_SVG, LIGHT_THEME, False, user_info, avatar_bytes, prog_langs, comp_langs, stats, streak_info)

    total_elapsed = time.perf_counter() - total_start
    log(f'\nFinished in {total_elapsed:.2f}s | Total GitHub GraphQL API calls: {sum(QUERY_COUNT.values())}')