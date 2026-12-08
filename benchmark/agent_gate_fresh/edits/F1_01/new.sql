with model_tests as (
    select coalesce(test.node_unique_id, edge.parent_unique_id) as model_unique_id,
           test.unique_id as test_unique_id
    from data_tests test
    left join edges edge
        on edge.child_unique_id = test.unique_id
       and test.node_unique_id is null
       and test.test_name is null
    where test.node_unique_id is not null
       or edge.child_unique_id is not null
),

models_tested as (
    select model.model_type, count(model_test.test_unique_id) as test_count
    from models model
    left join model_tests model_test on model_test.model_unique_id = model.unique_id
    group by model.unique_id, model.model_type
),

totals as (
    select count(distinct model_test.test_unique_id) as distinct_tests
    from model_tests model_test
    join models model on model.unique_id = model_test.model_unique_id
)

select count(*) as total_models,
       count(*) filter (where test_count > 0) as tested_models,
       any_value(distinct_tests) as total_tests,
       round(tested_models * 100.0 / nullif(total_models, 0), 2) as test_coverage_pct,
       round(total_tests * 1.0 / nullif(total_models, 0), 4) as test_to_model_ratio
from models_tested, totals
having test_coverage_pct < 80
