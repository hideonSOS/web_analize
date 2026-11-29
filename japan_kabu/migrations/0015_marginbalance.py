from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('japan_kabu', '0014_financialreport_pretax'),
    ]

    operations = [
        migrations.CreateModel(
            name='MarginBalance',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(db_index=True, max_length=12)),
                ('date', models.DateField(db_index=True)),
                ('status', models.CharField(blank=True, max_length=4)),
                ('loan_new', models.BigIntegerField(null=True)),
                ('loan_repay', models.BigIntegerField(null=True)),
                ('loan_bal', models.BigIntegerField(null=True)),
                ('lend_new', models.BigIntegerField(null=True)),
                ('lend_repay', models.BigIntegerField(null=True)),
                ('lend_bal', models.BigIntegerField(null=True)),
                ('loan_days', models.FloatField(null=True)),
                ('lend_days', models.FloatField(null=True)),
            ],
            options={
                'ordering': ['date'],
                'constraints': [models.UniqueConstraint(fields=('code', 'date'), name='uniq_marginbalance_code_date')],
            },
        ),
    ]
