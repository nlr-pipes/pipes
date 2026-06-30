from wagtail.blocks import (
    CharBlock,
    ChoiceBlock,
    RichTextBlock,
    StreamBlock,
    StructBlock,
)
from wagtail.contrib.table_block.blocks import TableBlock
from wagtail.embeds.blocks import EmbedBlock
from wagtail.images.blocks import ImageChooserBlock
from wagtailcodeblock.blocks import CodeBlock


class HeadingBlock(StructBlock):
    text = CharBlock(label="Heading text")
    level = ChoiceBlock(
        choices=[("h2", "H2"), ("h3", "H3"), ("h4", "H4")],
        default="h2",
        label="Level",
    )

    class Meta:
        icon = "title"
        label = "Heading"
        template = "blocks/heading.html"


class CommandBlock(StructBlock):
    command = CharBlock(label="Command")

    class Meta:
        icon = "code"
        label = "Command"
        template = "blocks/command.html"


class ImageBlock(StructBlock):
    image = ImageChooserBlock(label="Image")
    caption = CharBlock(label="Caption", required=False)

    class Meta:
        icon = "image"
        label = "Image"
        template = "blocks/image.html"


class CalloutBlock(StructBlock):
    type = ChoiceBlock(
        choices=[
            ("info", "Info"),
            ("tip", "Tip"),
            ("warning", "Warning"),
            ("danger", "Danger"),
        ],
        default="info",
        label="Type",
    )
    body = RichTextBlock(
        features=["bold", "italic", "link", "ul", "ol"],
        label="Body",
    )

    class Meta:
        icon = "warning"
        label = "Callout"
        template = "blocks/callout.html"


class ContentBlock(StreamBlock):
    heading = HeadingBlock()
    richtext = RichTextBlock(label="Rich Text", icon="edit")
    code = CodeBlock(label="Code", icon="code")
    command = CommandBlock()
    image = ImageBlock()
    callout = CalloutBlock()
    table = TableBlock(label="Table", icon="table")
    embed = EmbedBlock(label="Embed (YouTube, etc.)", icon="media")

    class Meta:
        icon = "edit"
        label = "Content"
