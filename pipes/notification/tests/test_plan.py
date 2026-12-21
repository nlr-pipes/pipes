from django.core import mail
from django.template.loader import render_to_string
from django.test import SimpleTestCase, override_settings

from pipes.notification.helpers.plan import (
    EmailPlan, RecipientGroup, parse_selection, resolve, send_plans, ticked)


def make_plan(**kw):
    defaults = dict(
        key='p', subject='Subj', body='<p>Hi</p>', html=True,
        to=[RecipientGroup('me', 'You', ['Me@x.org'], fixed=True),
            RecipientGroup('c1', 'Curator', ['c1@x.org'])],
        cc=[RecipientGroup('contacts', 'Contacts', ['k@x.org', 'me@x.org'])])
    defaults.update(kw)
    return EmailPlan(**defaults)


class ResolveTests(SimpleTestCase):
    @override_settings(PIPES_NOTIFICATION_CONTROLLED=False)
    def test_false_mode_ignores_selection_and_uses_all(self):
        to, cc = resolve(make_plan(), set())
        self.assertEqual(to, ['Me@x.org', 'c1@x.org'])
        self.assertEqual(cc, ['k@x.org'])  # me@x.org already in To

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_true_mode_fixed_plus_selected_only(self):
        to, cc = resolve(make_plan(), {'k@x.org'})
        self.assertEqual(to, ['Me@x.org'])
        self.assertEqual(cc, ['k@x.org'])

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_true_mode_ignores_address_not_in_plan(self):
        to, cc = resolve(make_plan(), {'c1@x.org', 'evil@x.org'})
        self.assertEqual(to, ['Me@x.org', 'c1@x.org'])
        self.assertEqual(cc, [])

    def test_parse_selection_lowercases(self):
        class P:
            def getlist(self, k):
                return ['A@x.org', ' b@x.org ']
        self.assertEqual(parse_selection(P()), {'a@x.org', 'b@x.org'})


class SendTests(SimpleTestCase):
    @override_settings(PIPES_NOTIFICATION_CONTROLLED=False)
    def test_sends_html_and_returns_addresses(self):
        sent = send_plans([make_plan()], set())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].content_subtype, 'html')
        self.assertEqual(mail.outbox[0].cc, ['k@x.org'])
        self.assertEqual(sorted(sent), ['c1@x.org', 'k@x.org', 'me@x.org'])

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=False)
    def test_per_recipient_one_message_each_with_cc(self):
        plan = make_plan(per_recipient=True)
        send_plans([plan], set())
        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(all(m.cc == ['k@x.org'] for m in mail.outbox))
        self.assertEqual([m.to for m in mail.outbox], [['Me@x.org'], ['c1@x.org']])

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_cc_only_is_promoted_to_to(self):
        plan = make_plan(to=[RecipientGroup('c1', 'Curator', ['c1@x.org'])],
                         cc=[RecipientGroup('contacts', 'Contacts', ['k@x.org'])])
        sent = send_plans([plan], {'k@x.org'})
        self.assertEqual(mail.outbox[0].to, ['k@x.org'])
        self.assertEqual(mail.outbox[0].cc, [])
        self.assertEqual(sent, ['k@x.org'])

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_fixed_cc_alone_never_makes_a_message(self):
        plan = make_plan(to=[RecipientGroup('c1', 'Curator', ['c1@x.org'])],
                         cc=[RecipientGroup('admin', 'You', ['adm@x.org'], fixed=True)])
        self.assertEqual(send_plans([plan], set()), [])
        self.assertEqual(mail.outbox, [])

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_nobody_selected_sends_nothing(self):
        plan = make_plan(to=[RecipientGroup('c1', 'Curator', ['c1@x.org'])], cc=[])
        self.assertEqual(send_plans([plan], set()), [])
        self.assertEqual(mail.outbox, [])

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=False,
                       EMAIL_BACKEND='pipes.notification.tests.test_plan.BrokenBackend')
    def test_backend_failure_returns_empty_without_raising(self):
        self.assertEqual(send_plans([make_plan()], set()), [])


from django.core.mail.backends.base import BaseEmailBackend  # noqa: E402


class BrokenBackend(BaseEmailBackend):
    def send_messages(self, messages):
        raise RuntimeError('boom')


class PreviewTemplateTests(SimpleTestCase):
    def render(self, plans):
        from pipes.notification.helpers.plan import controlled
        return render_to_string('notification/preview/_preview.html', {
            'plans': plans, 'environment': 'stage', 'controlled': controlled()})

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=False)
    def test_false_mode_everything_ticked_and_disabled(self):
        html = self.render([make_plan()])
        self.assertIn('stage', html)
        self.assertIn('Subj', html)
        import re
        for tag in re.findall(r'<input[^>]*name="recipients"[^>]*>', html):
            self.assertIn('disabled', tag)
            self.assertIn('checked', tag)

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_true_mode_unfixed_boxes_enabled_and_unticked(self):
        html = self.render([make_plan()])
        import re
        tags = {re.search(r'value="([^"]+)"', t).group(1): t
                for t in re.findall(r'<input[^>]*name="recipients"[^>]*>', html)}
        self.assertNotIn('disabled', tags['c1@x.org'])
        self.assertNotIn('checked', tags['c1@x.org'])
        self.assertIn('disabled', tags['Me@x.org'])
        self.assertIn('checked', tags['Me@x.org'])

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_default_ticked_group_is_ticked(self):
        plan = make_plan(to=[RecipientGroup('a', 'Approver', ['a@x.org'], default_ticked=True)], cc=[])
        html = self.render([plan])
        import re
        tag = re.search(r'<input[^>]*value="a@x.org"[^>]*>', html).group(0)
        self.assertIn('checked', tag)
        self.assertNotIn('disabled', tag)

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_preview_body_false_hides_body(self):
        html = self.render([make_plan(preview_body=False, body='SECRETBODY')])
        self.assertNotIn('SECRETBODY', html)

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_text_plan_in_pre_and_html_in_iframe(self):
        self.assertIn('<pre', self.render([make_plan(html=False, body='plain body')]))
        self.assertIn('<iframe', self.render([make_plan(html=True)]))


class PreviewEscapingTests(SimpleTestCase):
    """The body is rendered email text (a SafeString); the preview must still escape it (review finding)."""

    def render(self, plan):
        from pipes.notification.helpers.plan import controlled
        return render_to_string('notification/preview/_preview.html', {
            'plans': [plan], 'environment': 'dev', 'controlled': controlled()})

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_text_body_markup_is_escaped(self):
        from django.utils.safestring import mark_safe
        html = self.render(make_plan(html=False, body=mark_safe('Hi <img src=x onerror=alert(1)>')))
        self.assertNotIn('<img src=x', html)
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', html)

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_html_body_is_escaped_inside_the_srcdoc_attribute(self):
        from django.utils.safestring import mark_safe
        body = mark_safe('<!doctype html><meta charset="utf-8"><div style="x">Hi</div>')
        html = self.render(make_plan(html=True, body=body))
        srcdoc = html.split('srcdoc="', 1)[1].split('"', 1)[0]
        self.assertIn('&lt;div style=&quot;x&quot;&gt;', srcdoc)
        self.assertNotIn('<', srcdoc)
        self.assertIn('sandbox', html)
