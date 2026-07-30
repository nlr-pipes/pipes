from comments.models import Comment
from django import forms
from tinymce.widgets import TinyMCE


COMMENT_BOX_MCE_ATTRS = {
    'theme': 'silver',
    'height': 300,
    'width': '100%',
    'menubar': False,
    'plugins': 'advlist,autolink,lists,link,image,charmap,print,preview,anchor,'
    'searchreplace,visualblocks,code,fullscreen,insertdatetime,media,table,paste,'
    'code,help,wordcount',
    'toolbar': 'bold italic underline strikethrough forecolor backcolor | '
    'bullist numlist outdent indent | alignleft aligncenter alignright alignjustify | '
    'link | removeformat help',
}


class CommentForm(forms.ModelForm):
    content = forms.CharField(label='New Comment', widget=TinyMCE(mce_attrs=COMMENT_BOX_MCE_ATTRS))

    class Meta:
        model = Comment
        fields = ('content',)
