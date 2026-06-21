"""Convert dashboard templates to extend shared base layouts."""
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / 'templates' / 'accounts' / 'dashboard'

CUSTOMER_TEMPLATES = [
    'customer_dashboard.html',
    'customer_profile.html',
    'change_password.html',
    'delete_account.html',
    'subscription_details.html',
    'subscription_plans.html',
    'payment_history.html',
    'trainer_info.html',
    'workout_progress.html',
    'goals_management.html',
    'resources_downloads.html',
    'notifications_list.html',
    'customer_messages.html',
]

TRAINER_TEMPLATES = [
    'trainer_dashboard.html',
    'trainer_clients.html',
    'trainer_sessions.html',
    'trainer_schedule.html',
    'trainer_messages.html',
    'trainer_progress.html',
    'trainer_resources.html',
    'trainer_reports.html',
    'trainer_profile.html',
]

SIDEBAR_STYLE_PATTERNS = [
    r'\.sidebar\s*\{[^}]*\}',
    r'\.sidebar\s+\.nav-link\s*\{[^}]*\}',
    r'\.sidebar\s+\.nav-link:hover[^}]*\}',
    r'\.notification-badge\s*\{[^}]*\}',
]


def extract_title(text: str, default: str) -> str:
    match = re.search(r'<title>(.*?)</title>', text, re.IGNORECASE | re.DOTALL)
    if not match:
        return default
    return match.group(1).replace(' - FitnessHub', '').strip()


def extract_page_styles(text: str) -> str:
    styles = re.findall(r'<style>(.*?)</style>', text, re.DOTALL | re.IGNORECASE)
    if not styles:
        return ''
    combined = '\n'.join(styles)
    for pattern in SIDEBAR_STYLE_PATTERNS:
        combined = re.sub(pattern, '', combined, flags=re.DOTALL)
    combined = re.sub(r'\n\s*\n+', '\n', combined).strip()
    return combined


def extract_main_content(text: str) -> str:
    patterns = [
        r'<!-- Main Content -->\s*<div class="col-md-9 col-lg-10 ms-auto">\s*<div class="p-4">(.*)</div>\s*</div>\s*</div>\s*</div>',
        r'<div class="col-md-9 col-lg-10 ms-auto">\s*<div class="p-4">(.*)</div>\s*</div>\s*</div>\s*</div>',
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
        if match:
            content = match.group(1)
            content = re.sub(
                r'<!-- Alert Messages -->.*?{% endif %}\s*',
                '',
                content,
                count=1,
                flags=re.DOTALL,
            )
            return content.strip()

    raise ValueError('Could not locate main content block')


def extract_scripts(text: str) -> str:
    scripts = []
    for match in re.finditer(r'<script[^>]*>.*?</script>', text, re.DOTALL | re.IGNORECASE):
        script = match.group(0)
        if 'bootstrap.bundle.min.js' in script:
            continue
        scripts.append(script)
    return '\n'.join(scripts).strip()


def convert_template(path: Path, base_template: str, default_title: str) -> None:
    text = path.read_text(encoding='utf-8')
    if '{% extends' in text:
        print(f'Skip (already converted): {path.name}')
        return

    title = extract_title(text, default_title)
    page_styles = extract_page_styles(text)
    content = extract_main_content(text)
    scripts = extract_scripts(text)

    output = [f'{{% extends "{base_template}" %}}', f'{{% block title %}}{title}{{% endblock %}}', '']

    if page_styles:
        output.extend(['{% block extra_css %}', '<style>', page_styles, '</style>', '{% endblock %}', ''])

    output.extend(['{% block content %}', content, '{% endblock %}', ''])

    if scripts:
        output.extend(['{% block extra_js %}', scripts, '{% endblock %}', ''])

    path.write_text('\n'.join(output), encoding='utf-8')
    print(f'Converted: {path.name}')


def main():
    for name in CUSTOMER_TEMPLATES:
        convert_template(
            BASE / name,
            'accounts/dashboard/customer_base.html',
            name.replace('.html', '').replace('_', ' ').title(),
        )

    for name in TRAINER_TEMPLATES:
        convert_template(
            BASE / name,
            'accounts/dashboard/trainer_base.html',
            name.replace('.html', '').replace('_', ' ').title(),
        )


if __name__ == '__main__':
    main()
