select
    channel,
    count(*) as contact_count,
    count(distinct email) as unique_emails
from (
    select lower(email) as email, 'newsletter' as channel
    from newsletter_signups
    union
    select lower(email) as email, 'event' as channel
    from event_registrations
) as contacts
group by channel
order by channel
