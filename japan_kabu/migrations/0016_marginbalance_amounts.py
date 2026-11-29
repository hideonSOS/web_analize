from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('japan_kabu', '0015_marginbalance'),
    ]

    operations = [
        migrations.AddField(
            model_name='marginbalance',
            name='loan_amt',
            field=models.BigIntegerField(null=True),
        ),
        migrations.AddField(
            model_name='marginbalance',
            name='lend_amt',
            field=models.BigIntegerField(null=True),
        ),
    ]
