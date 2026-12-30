from pathlib import Path
import re
import jinja2
import yaml
from ansible.plugins.test.core import TestModule as AnsibleTests
from ansible.plugins.filter.core import FilterModule
ROOT = Path(__file__).resolve().parents[2]

def test_production_ansible_templating_rejects_errors_and_accepts_listener():
    from ansible.template import Templar, trust_as_template
    variables = {'production_services_enabled': True, 'asl_iax_port': 4569,
                 'validation_sockets': {'rc': 0, 'stdout': 'udp UNCONN 0 0 0.0.0.0:4569 0.0.0.0:*'},
                 'validation_node_auth': {'rc': 0, 'stdout': '     Error: Incoming IAX failed', 'stderr': ''}}
    templar = Templar(variables=variables)
    assert templar.template(trust_as_template(expressions()['iax_socket'])) == 'PASS'
    assert templar.template(trust_as_template(expressions()['node_authentication'])) == 'FAIL'

def tasks(role):
    return yaml.safe_load((ROOT / 'roles' / role / 'tasks/main.yml').read_text())

def environment():
    env = jinja2.Environment()
    env.tests.update(AnsibleTests().tests())
    env.filters.update(FilterModule().filters())
    return env

def expressions():
    return next(t for t in tasks('validation') if t['name'] == 'Normalize validation checks to bounded statuses')['ansible.builtin.set_fact']['validation_checks']

def test_real_udp_listener_is_accepted():
    for port, expected in [(4569, 'PASS'), (45690, 'FAIL')]:
        result = environment().from_string(expressions()['iax_socket']).render(production_services_enabled=True, asl_iax_port=4569, validation_sockets={'rc': 0, 'stdout': f'udp UNCONN 0 0 0.0.0.0:{port} 0.0.0.0:*'})
        assert result.strip() == expected

def test_exit_zero_with_indented_auth_error_is_rejected():
    for output, expected in [('        OK: Registered', 'PASS'), ('     Error: Incoming connections failed', 'FAIL')]:
        result = environment().from_string(expressions()['node_authentication']).render(production_services_enabled=True, validation_node_auth={'rc': 0, 'stdout': output, 'stderr': ''})
        assert result.strip() == expected

def test_echolink_directive_matches_packaged_trailing_comment():
    for name in ['Enable the EchoLink channel module for production', 'Disable the EchoLink channel module outside production']:
        task = next(t for t in tasks('echolink') if t['name'] == name)
        pattern = task['ansible.builtin.lineinfile']['regexp']
        assert re.search(pattern, 'noload  = chan_echolink.so               ; Echolink Channel Driver')
        assert not re.search(pattern, ';noload = chan_echolink.so')

def test_only_invalid_stock_echolink_example_becomes_template():
    task = next(t for t in tasks('echolink') if t['name'] == 'Disable only the invalid packaged EchoLink example')
    assert task['ansible.builtin.lineinfile']['path'] == '/etc/asterisk/echolink.conf'
    assert task['ansible.builtin.lineinfile']['line'] == '[node-factory-packaged-example](!)'
    expression = '{{ ' + task['when'][-1] + ' }}'
    for text, expected in [('[el0]\ncall = INVALID ; Change this!\n', 'True'), ('[el0](!)\ncall = INVALID\n', 'True'), ('[el0]\ncall = N0CALL-L\n', 'False')]:
        assert environment().from_string(expression).render(echolink_packaged_conf={'content': __import__('base64').b64encode(text.encode()).decode()}).strip() == expected

def test_custom_echolink_inherits_packaged_operational_defaults():
    template = (ROOT / 'roles/echolink/templates/echolink.conf.j2').read_text()
    assert template.splitlines()[0] == '[el0](node-factory-packaged-example)'
    assert 'call = {{ echolink_call }}' in template
    assert 'pwd = {{ vault_echolink_password }}' in template
    assert 'astnode = {{ echolink_astnode }}' in template
