"""Built-in template tags (see TEMPLATES in settings)."""
from django import template
from django.utils.safestring import mark_safe

register = template.Library()


class CaptureNode(template.Node):
    def __init__(self, nodelist, name):
        self.nodelist, self.name = nodelist, name

    def render(self, context):
        context[self.name] = mark_safe(self.nodelist.render(context).strip())  # already autoescaped inside
        return ""


@register.tag
def capture(parser, token):
    """{% capture name %}...{% endcapture %}: lets one {% block %} fill the title and the social meta tags."""
    name = token.split_contents()[1]
    nodelist = parser.parse(("endcapture",))
    parser.delete_first_token()
    return CaptureNode(nodelist, name)
